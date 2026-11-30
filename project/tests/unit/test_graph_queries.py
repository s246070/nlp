import pytest

from project.backend.graph.graph_queries import GraphQueries
from project.backend.graph.stock_graph import StockGraph


@pytest.fixture
def graph_data():
    graph = StockGraph()
    vestas = graph.add_company("Vestas")
    maersk = graph.add_company("Maersk")
    vws = graph.add_stock_listing(vestas, "VWS.CO", "DKK")
    maersk_listing = graph.add_stock_listing(maersk, "MAERSK-B.CO", "DKK")
    for day, close in [("2026-09-03", 110), ("2026-09-01", 100), ("2026-09-02", 105)]:
        graph.add_price_observation(vws, day, close - 1, close + 2, close - 2, close)
    graph.add_price_observation(maersk_listing, "2026-09-04", 200, 210, 190, 205)

    article = graph.add_news_article("Order and earnings", "2026-09-02T12:00:00+00:00", "https://example.com/1", "Vestas won an order. Earnings increased.")
    graph.add_annotation(vestas, article, "Earnings increased.")
    graph.add_annotation(vestas, article, "Vestas won an order.")
    graph.add_annotation(vestas, article, "Vestas won an order.")
    other = graph.add_news_article("Shipping", "2026-09-02", "https://example.com/2", "Maersk expanded capacity.")
    graph.add_annotation(maersk, other, "Maersk expanded capacity.")
    later = graph.add_news_article("Later order", "2026-09-04", "https://example.com/3", "Vestas announced a contract.")
    graph.add_annotation(vestas, later, "Vestas announced a contract.")
    graph.add_news_article("Unannotated", "2026-09-02", "https://example.com/4", "Unrelated information.")
    return GraphQueries(graph.graph), vestas, maersk, article


def test_latest_trading_date_is_ticker_specific(graph_data):
    queries, *_ = graph_data
    assert queries.get_latest_trading_date("VWS.CO") == "2026-09-03"
    assert queries.get_latest_trading_date("MAERSK-B.CO") == "2026-09-04"
    assert queries.get_latest_trading_date("UNKNOWN") is None


def test_prices_use_inclusive_dates_and_chronological_order(graph_data):
    queries, *_ = graph_data
    prices = queries.get_stock_prices("VWS.CO", "2026-09-01", "2026-09-02")
    assert [p["date"] for p in prices] == ["2026-09-01", "2026-09-02"]
    assert prices[0] == {"date": "2026-09-01", "currency": "DKK", "opening_price": 99.0,
                         "high_price": 102.0, "low_price": 98.0, "closing_price": 100.0}
    assert prices[1]["closing_price"] == 105.0


def test_news_filters_company_and_date_and_groups_passages(graph_data):
    queries, *_ = graph_data
    news = queries.get_stock_news("VWS.CO", "2026-09-02", "2026-09-02")
    assert len(news) == 1
    assert news[0]["url"] == "https://example.com/1"
    assert news[0]["datePublished"][:10] == "2026-09-02"
    assert news[0]["passages"] == ["Vestas won an order.", "Earnings increased."]
    assert [a["url"] for a in queries.get_stock_news("MAERSK-B.CO", "2026-09-02", "2026-09-02")] == ["https://example.com/2"]


def test_annotation_lookup_is_company_specific(graph_data):
    queries, vestas, maersk, article = graph_data
    assert queries.has_annotation(vestas, article) is True
    assert queries.has_annotation(maersk, article) is False


def test_empty_results(graph_data):
    queries, *_ = graph_data
    assert queries.get_stock_prices("UNKNOWN", "2026-09-01", "2026-09-04") == []
    assert queries.get_stock_news("VWS.CO", "2026-09-05", "2026-09-06") == []
