from unittest.mock import Mock

import pytest
from rdflib import URIRef

from project.backend.graph.graph_queries import GraphQueries
from project.backend.graph.stock_graph import StockGraph
from project.backend.ingestion.data_fetcher import DataFetcher
from project.backend.ingestion.graph_updater import GraphUpdater
from project.backend.ingestion.sync_state import SyncState
from project.backend.llm.passage_extractor import PassageExtractor


TICKER = "VWS.CO"
COMPANY = "Vestas"
COMPANY_URI = URIRef("https://example.org/stocks/company/Vestas")
START = "2026-09-01"
END = "2026-09-03"


@pytest.fixture
def updater(tmp_path):
    fetcher = Mock(spec=DataFetcher)
    graph = Mock(spec=StockGraph)
    graph.add_company.return_value = COMPANY_URI
    graph.add_stock_listing.return_value = URIRef("https://example.org/stocks/listing/VWS.CO")
    queries = Mock(spec=GraphQueries)
    queries.has_annotation.return_value = False
    extractor = Mock(spec=PassageExtractor)
    state = Mock(spec=SyncState)
    state.is_processed.return_value = False
    updater = GraphUpdater(fetcher, graph, queries, extractor, state, tmp_path / "graph.ttl")
    # Persistence is tested separately; no actual file writes in these unit tests.
    updater.save = Mock()
    return updater


def observation(close):
    return {"currency": "DKK", "opening_price": 100.0, "high_price": 110.0,
            "low_price": 95.0, "closing_price": close}


def article(article_id="a1", day="2026-09-02"):
    return {"uuid": article_id, "headline": "New order", "datePublished": day,
            "url": f"https://example.com/{article_id}", "articleBody": None}


def test_only_finite_prices_are_written(updater):
    updater.data_fetcher.get_stock_prices.return_value = {
        START: observation(105.0), "2026-09-02": observation(float("nan")), END: observation(float("inf"))
    }
    assert updater.update_stock_prices(TICKER, COMPANY_URI, START, END) == 1
    updater.stock_graph.add_stock_listing.assert_called_once_with(COMPANY_URI, TICKER, "DKK")
    updater.stock_graph.add_price_observation.assert_called_once_with(
        listing=updater.stock_graph.add_stock_listing.return_value, trading_date=START,
        open_price=100.0, high_price=110.0, low_price=95.0, close_price=105.0
    )


def test_price_retrieval_failure_raises(updater):
    updater.data_fetcher.get_stock_prices.return_value = None
    with pytest.raises(RuntimeError, match="Failed to fetch stock prices"):
        updater.update_stock_prices(TICKER, COMPANY_URI, START, END)
    updater.stock_graph.add_price_observation.assert_not_called()


def test_processed_articles_are_skipped(updater):
    updater.sync_state.is_processed.return_value = True
    result = updater.update_stock_news(TICKER, COMPANY, COMPANY_URI, {"a1": article()})
    assert result["skipped"] == 1
    updater.data_fetcher.get_article_body.assert_not_called()
    updater.passage_extractor.extract_passages.assert_not_called()


def test_existing_annotation_recovers_missing_sync_state(updater):
    updater.graph_queries.has_annotation.return_value = True
    result = updater.update_stock_news(TICKER, COMPANY, COMPANY_URI, {"a1": article()})
    assert result["skipped"] == 1
    updater.sync_state.mark_processed.assert_called_once_with(TICKER, "a1", "processed")
    updater.data_fetcher.get_article_body.assert_not_called()


def test_relevant_article_adds_annotations_and_marks_processed(updater):
    body = "Vestas won a contract."
    updater.data_fetcher.get_article_body.return_value = body
    updater.passage_extractor.extract_passages.return_value = [{"exact": body, "prefix": ""}]
    updater.stock_graph.add_news_article.return_value = URIRef("https://example.com/a1")

    result = updater.update_stock_news(TICKER, COMPANY, COMPANY_URI, {"a1": article()})
    assert result == {"processed": 1, "irrelevant": 0, "skipped": 0, "failed": 0, "passages": 1}
    updater.passage_extractor.extract_passages.assert_called_once_with(company=COMPANY, headline="New order", article_body=body)
    updater.stock_graph.add_news_article.assert_called_once_with(headline="New order", date_published="2026-09-02",
                                                               url="https://example.com/a1", article_body=body)
    updater.stock_graph.add_annotation.assert_called_once_with(company=COMPANY_URI,
        article=URIRef("https://example.com/a1"), exact=body, prefix="")
    updater.sync_state.mark_processed.assert_called_once_with(TICKER, "a1", "processed")


def test_irrelevant_article_is_recorded_without_annotation(updater):
    updater.data_fetcher.get_article_body.return_value = "Unrelated article."
    updater.passage_extractor.extract_passages.return_value = []
    result = updater.update_stock_news(TICKER, COMPANY, COMPANY_URI, {"a1": article()})
    assert result["irrelevant"] == 1
    updater.sync_state.mark_processed.assert_called_once_with(TICKER, "a1", "irrelevant")
    updater.stock_graph.add_news_article.assert_not_called()
    updater.stock_graph.add_annotation.assert_not_called()


@pytest.mark.parametrize("failure", ["download", "extraction"])
def test_failed_articles_remain_eligible_for_retry(updater, failure):
    updater.data_fetcher.get_article_body.return_value = None if failure == "download" else "Article body."
    updater.passage_extractor.extract_passages.side_effect = RuntimeError("Model unavailable")
    result = updater.update_stock_news(TICKER, COMPANY, COMPANY_URI, {"a1": article()})
    assert result["failed"] == 1
    updater.sync_state.mark_processed.assert_not_called()
    updater.stock_graph.add_news_article.assert_not_called()
    updater.stock_graph.add_annotation.assert_not_called()


def test_company_update_filters_supplied_news_and_avoids_live_fetch(updater):
    updater.update_stock_prices = Mock(return_value=2)
    updater.update_stock_news = Mock(return_value={"processed": 1})
    news = {"a1": article("a1", START), "a2": article("a2", "2026-08-31"),
            "a3": article("a3", END), "a4": article("a4", "2026-09-04")}
    result = updater.update_company(TICKER, COMPANY, START, END, news=news)
    updater.update_stock_news.assert_called_once_with(TICKER, COMPANY, COMPANY_URI, {"a1": news["a1"], "a3": news["a3"]})
    updater.data_fetcher.get_stock_news.assert_not_called()
    assert result == {"ticker": TICKER, "company": COMPANY, "price_observations": 2, "news": {"processed": 1}}


def test_reversed_interval_is_rejected(updater):
    with pytest.raises(ValueError, match="Start date"):
        updater.update_company(TICKER, COMPANY, END, START)
    updater.stock_graph.add_company.assert_not_called()
    updater.data_fetcher.get_stock_prices.assert_not_called()


def test_save_persists_graph_and_state(tmp_path):
    graph = StockGraph()
    company = graph.add_company(COMPANY)
    state = SyncState(tmp_path / "sync_state.json")
    state.mark_processed(TICKER, "a1", "irrelevant")
    path = tmp_path / "graph.ttl"
    updater = GraphUpdater(Mock(spec=DataFetcher), graph, GraphQueries(graph.graph),
                           Mock(spec=PassageExtractor), state, path)
    updater.save()

    restored = StockGraph()
    restored.load(str(path))
    assert (company, None, None) in restored.graph
    assert SyncState(state.filepath).get_status(TICKER, "a1") == "irrelevant"
    assert not path.with_suffix(".tmp").exists()
