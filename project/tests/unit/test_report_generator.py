import json
from unittest.mock import Mock

import pytest

from project.backend.llm.report_generator import ReportGenerator


def price(day, close, high, low):
    return {"date": day, "currency": "DKK", "opening_price": close,
            "closing_price": close, "high_price": high, "low_price": low}


def article(day, url, passages):
    return {"headline": "News", "datePublished": day, "url": url, "passages": passages}


@pytest.fixture
def evidence():
    return {"company": "Vestas", "ticker": "VWS.CO", "start_date": "2026-09-01",
            "end_date": "2026-09-03", "prices": [price("2026-09-03", 105, 108, 100),
                price("2026-09-01", 100, 102, 95), price("2026-09-02", 110, 115, 100)],
            "news": [article("2026-09-02", "https://example.com/1", ["Vestas won an order."])]}


def test_price_statistics(evidence):
    stats = ReportGenerator.calculate_price_statistics(evidence["prices"])
    assert stats["trading_days"] == 3
    assert stats["starting_close"] == 100
    assert stats["ending_close"] == 105
    assert stats["absolute_change"] == 5
    assert stats["percentage_change"] == 5
    assert stats["highest_price"] == 115
    assert stats["highest_price_date"] == "2026-09-02"
    assert stats["lowest_price"] == 95
    assert stats["lowest_price_date"] == "2026-09-01"
    assert stats["largest_daily_gain"] == {"date": "2026-09-02", "percentage_change": 10.0}
    assert stats["largest_daily_loss"] == {"date": "2026-09-03", "percentage_change": -4.55}


def test_empty_and_single_price_statistics():
    assert ReportGenerator.calculate_price_statistics([]) is None
    stats = ReportGenerator.calculate_price_statistics([price("2026-09-01", 100, 105, 99)])
    for key in ["absolute_change", "percentage_change", "largest_daily_gain", "largest_daily_loss"]:
        assert stats[key] is None


def test_news_deduplication_and_source_ids():
    url = "https://example.com/1"
    news = [article("2026-09-03", url, ["New development."]),
            article("2026-09-01", url, ["Order won.", " "]),
            article("2026-09-01", url, ["Order   won.", "Revenue increased."])]
    prepared = ReportGenerator.prepare_news(news)
    assert [a["source_id"] for a in prepared] == ["N1", "N2"]
    assert prepared[0]["passages"] == ["Order won.", "Revenue increased."]
    assert prepared[0]["source_urls"] == [url]
    assert prepared[1]["datePublished"] == "2026-09-03"


def test_report_sends_prepared_evidence_to_mocked_llm(evidence):
    client = Mock()
    summary = "Vestas won an order [N1]."
    client.chat.completions.create.return_value.choices = [Mock(message=Mock(content=summary))]
    report = ReportGenerator(client, "test-model").generate_report(evidence)
    kwargs = client.chat.completions.create.call_args.kwargs
    payload = json.loads(kwargs["messages"][1]["content"])
    assert kwargs["model"] == "test-model"
    assert payload == {k: v for k, v in report.items() if k != "summary"}
    assert payload["price_statistics"]["percentage_change"] == 5
    assert payload["news"][0]["source_id"] == "N1"
    assert payload["news_statistics"] == {"retrieved_articles": 1, "unique_articles": 1, "consolidated_duplicates": 0}
    assert report["summary"] == summary


def test_report_requires_evidence(evidence):
    client = Mock()
    evidence.update(prices=[], news=[])
    with pytest.raises(ValueError, match="No financial evidence"):
        ReportGenerator(client, "test-model").generate_report(evidence)
    client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize("summary", [None, "   "])
def test_empty_model_report_raises_error(evidence, summary):
    client = Mock()
    client.chat.completions.create.return_value.choices = [Mock(message=Mock(content=summary))]
    with pytest.raises(ValueError, match="empty report"):
        ReportGenerator(client, "test-model").generate_report(evidence)
