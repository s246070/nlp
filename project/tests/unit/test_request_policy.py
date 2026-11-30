from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from project.backend.ingestion import request_policy as module
from project.backend.ingestion.request_policy import RequestPolicy


@pytest.fixture
def policy(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(module, "time", SimpleNamespace(
        monotonic=lambda: clock.now,
        sleep=lambda seconds: setattr(clock, "now", clock.now + seconds)
    ))
    session = Mock(spec=requests.Session)
    return RequestPolicy(session), session, clock


def reply(status=200, text="", headers=None):
    return Mock(status_code=status, text=text, headers=headers or {})


def test_robots_rules_are_cached_and_wildcards_are_respected(policy):
    policy, session, _ = policy
    session.get.side_effect = [reply(text="User-agent: *\nDisallow: /private/*\nAllow: /private/public$"), reply()]
    assert policy.get_article("https://example.com/private/secret") is None
    assert policy.get_article("https://example.com/private/public") is not None
    assert policy.get_article("https://example.com/private/other") is None
    assert session.get.call_count == 2


@pytest.mark.parametrize("status", [403, 500])
def test_unavailable_robots_prevents_article_request(policy, status):
    policy, session, _ = policy
    session.get.return_value = reply(status=status)
    assert policy.get_article("https://example.com/news") is None
    assert policy.get_article("https://example.com/other") is None
    assert session.get.call_count == 1


def test_missing_robots_allows_article(policy):
    policy, session, _ = policy
    session.get.side_effect = [reply(404), reply()]
    assert policy.get_article("https://example.com/news") is not None
    assert session.get.call_count == 2


def test_publisher_request_rate_and_crawl_delay(policy):
    policy, session, clock = policy
    session.get.side_effect = [reply(text="User-agent: *\nCrawl-delay: 3\nRequest-rate: 2/10"), reply(), reply()]
    assert policy.get_article("https://example.com/a") is not None
    assert clock.now == 105.0
    assert policy.get_article("https://example.com/b") is not None
    assert clock.now == 110.0


@pytest.mark.parametrize("status", [429, 503])
def test_retry_after_defers_host_without_immediate_retry(policy, status):
    policy, session, clock = policy
    session.get.side_effect = [reply(404), reply(status, headers={"Retry-After": "120"}), reply()]
    assert policy.get_article("https://example.com/a") is None
    assert policy.get_article("https://example.com/b") is None
    assert session.get.call_count == 2
    clock.now += 120
    assert policy.get_article("https://example.com/b") is not None
    assert session.get.call_count == 3


def test_retry_after_http_date():
    date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True)
    assert 115 <= RequestPolicy.retry_delay(date) <= 120
    assert RequestPolicy.retry_delay("invalid") == 60.0


def test_redirect_destination_is_checked_before_request(policy):
    policy, session, _ = policy
    session.get.side_effect = [reply(404), reply(302, headers={"Location": "https://other.example/private"}),
                               reply(text="User-agent: *\nDisallow: /private")]
    assert policy.get_article("https://example.com/news") is None
    assert [call.args[0] for call in session.get.call_args_list] == [
        "https://example.com/robots.txt", "https://example.com/news", "https://other.example/robots.txt"
    ]
