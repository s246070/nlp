from types import SimpleNamespace
from unittest.mock import Mock, call

import pandas as pd
import pytest
import requests

from project.backend.ingestion import data_fetcher as module
from project.backend.ingestion.data_fetcher import DataFetcher, YFRateLimitError
from project.backend.ingestion import request_policy
from project.backend.ingestion.request_policy import RequestPolicy


@pytest.fixture
def fetcher(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    fake_time = SimpleNamespace(monotonic=lambda: clock.now,
                                sleep=lambda seconds: setattr(clock, "now", clock.now + seconds))
    monkeypatch.setattr(module, "time", fake_time)
    monkeypatch.setattr(request_policy, "time", fake_time)
    session = Mock(spec=requests.Session)
    return DataFetcher(session), session


def response(url, text, status=200):
    return Mock(url=url, text=text, status_code=status, headers={})


def article_responses(session, url):
    session.get.side_effect = [response("https://example.com/robots.txt", "User-agent: *\nAllow: /"),
                               response(url, "<html>article</html>")]


def test_article_body_is_extracted_and_validated(fetcher, monkeypatch):
    fetcher, session = fetcher
    url = "https://example.com/news"
    body = "Vestas announced a new contract. " * 25
    article_responses(session, url)
    extract = Mock(return_value=body)
    detect = Mock(return_value="en")
    monkeypatch.setattr(module.trafilatura, "extract", extract)
    monkeypatch.setattr(module, "detect", detect)

    assert fetcher.get_article_body(url) == body
    session.get.assert_has_calls([
        call("https://example.com/robots.txt", headers={"Accept": "text/plain", "User-Agent": RequestPolicy.USER_AGENT},
             timeout=20, allow_redirects=False),
        call(url, headers={"Accept": "text/html", "User-Agent": RequestPolicy.USER_AGENT},
             timeout=20, allow_redirects=False)
    ])
    assert session.get.call_count == 2
    detect.assert_called_once_with(body)


@pytest.mark.parametrize("body, language", [(None, "en"), ("Too short.", "en"), ("word " * 100, "da")])
def test_rejects_invalid_or_non_english_body(fetcher, monkeypatch, body, language):
    fetcher, session = fetcher
    article_responses(session, "https://example.com/news")
    monkeypatch.setattr(module.trafilatura, "extract", Mock(return_value=body))
    monkeypatch.setattr(module, "detect", Mock(return_value=language))
    assert fetcher.get_article_body("https://example.com/news") is None


def test_failed_article_request_returns_none(fetcher):
    fetcher, session = fetcher
    session.get.side_effect = [response("https://example.com/robots.txt", "User-agent: *\nAllow: /"),
                               requests.Timeout("Request timed out")]
    assert fetcher.get_article_body("https://example.com/news") is None


def test_price_conversion_and_inclusive_end_date(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    ticker.get_fast_info.return_value = {"currency": "DKK"}
    ticker.history.return_value = pd.DataFrame(
        {"Open": [100.0], "High": [110.0], "Low": [95.0], "Close": [105.0]},
        index=pd.to_datetime(["2026-09-02"])
    )
    monkeypatch.setattr(module.yf, "Ticker", Mock(return_value=ticker))

    prices = fetcher.get_stock_prices("VWS.CO", "2026-09-01", "2026-09-02")
    assert prices == {"2026-09-02": {"opening_price": 100.0, "closing_price": 105.0,
                                      "low_price": 95.0, "high_price": 110.0, "currency": "DKK"}}
    ticker.history.assert_called_once_with(start="2026-09-01", end="2026-09-03", auto_adjust=False)


def test_distinguishes_empty_prices_from_failed_request(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    ticker.get_fast_info.return_value = {"currency": "DKK"}
    ticker.history.return_value = pd.DataFrame()
    monkeypatch.setattr(module.yf, "Ticker", Mock(return_value=ticker))
    assert fetcher.get_stock_prices("VWS.CO", "2026-09-01", "2026-09-02") == {}
    ticker.history.side_effect = RuntimeError("Unavailable")
    assert fetcher.get_stock_prices("VWS.CO", "2026-09-01", "2026-09-02") is None


def yahoo_article(article_id, url, day="2026-09-02", premium=False, content_type="STORY"):
    return {"id": article_id, "content": {"title": "Test news", "pubDate": f"{day}T12:00:00+00:00",
            "canonicalUrl": {"url": url}, "contentType": content_type,
            "finance": {"premiumFinance": {"isPremiumNews": premium}}}}


def fake_yahoo(monkeypatch, ticker):
    locale = SimpleNamespace(lang="da-DK", region="DK")
    fake = SimpleNamespace(config=SimpleNamespace(locale=locale), Ticker=Mock(return_value=ticker))
    monkeypatch.setattr(module, "yf", fake)
    return locale


def test_news_filters_and_deduplicates_across_feeds(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    fallback = yahoo_article("fallback", "https://example.com/fallback", "2026-09-03", content_type="OUTLINK")
    fallback["content"]["clickThroughUrl"] = fallback["content"].pop("canonicalUrl")
    invalid_date = yahoo_article("invalid", "https://example.com/invalid")
    invalid_date["content"]["pubDate"] = "invalid"
    ticker.get_news.return_value = [
        yahoo_article("valid", "https://example.com/valid", "2026-09-01"),
        yahoo_article("duplicate-url", "https://example.com/valid"),
        yahoo_article("valid", "https://example.com/duplicate-id"),
        yahoo_article("premium", "https://example.com/premium", premium=True),
        yahoo_article("video", "https://example.com/video", content_type="VIDEO"),
        yahoo_article("old", "https://example.com/old", "2026-08-31"),
        yahoo_article("future", "https://example.com/future", "2026-09-04"),
        invalid_date, fallback, {"id": "incomplete", "content": {}}
    ]
    locale = fake_yahoo(monkeypatch, ticker)

    news = fetcher.get_stock_news("VWS.CO", "2026-09-01", "2026-09-03")
    assert set(news) == {"valid", "fallback"}
    assert news["valid"] == {"uuid": "valid", "headline": "Test news", "datePublished": "2026-09-01",
                             "url": "https://example.com/valid", "articleBody": None}
    assert news["fallback"]["datePublished"] == "2026-09-03"
    assert ticker.get_news.call_count == 12
    assert (locale.lang, locale.region) == ("da-DK", "DK")


def test_all_news_requests_fail_and_locale_is_restored(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    ticker.get_news.side_effect = RuntimeError("Unavailable")
    locale = fake_yahoo(monkeypatch, ticker)
    assert fetcher.get_stock_news("VWS.CO", "2026-09-01", "2026-09-03") is None
    assert (locale.lang, locale.region) == ("da-DK", "DK")



def test_yahoo_rate_limit_stops_other_feeds_and_tickers(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    ticker.get_news.side_effect = YFRateLimitError()
    locale = fake_yahoo(monkeypatch, ticker)

    assert fetcher.get_stock_news("VWS.CO", "2026-09-01", "2026-09-03") is None
    assert fetcher.get_stock_news("ENR.DE", "2026-09-01", "2026-09-03") is None
    assert fetcher.get_stock_prices("ENR.DE", "2026-09-01", "2026-09-03") is None
    assert ticker.get_news.call_count == 1
    ticker.get_fast_info.assert_not_called()
    assert (locale.lang, locale.region) == ("da-DK", "DK")


def test_yahoo_requests_are_paced(fetcher, monkeypatch):
    fetcher, _ = fetcher
    ticker = Mock()
    times = []
    def get_news(**kwargs):
        times.append(module.time.monotonic())
        return []
    ticker.get_news.side_effect = get_news
    fake_yahoo(monkeypatch, ticker)
    assert fetcher.get_stock_news("VWS.CO", "2026-09-01", "2026-09-03") == {}
    assert len(times) == 12
    assert all(b - a >= 2 for a, b in zip(times, times[1:]))
