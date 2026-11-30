import time
import requests
from datetime import datetime, date
import pandas as pd
import trafilatura
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from project.backend.ingestion.request_policy import RequestPolicy

from langdetect import detect, DetectorFactory

# langdetect is a non-deterministic algorithm, so we set a fixed seed for reproducibility
DetectorFactory.seed = 42


class DataFetcher:
    def __init__(self, session: requests.Session):
        self.session = session
        self.request_policy = RequestPolicy(session)
        self.yahoo_last_request = None
        self.yahoo_blocked_until = 0.0

    def _yahoo_request(self, operation):
        """Pace yfinance calls and defer further requests after a reported limit."""
        now = time.monotonic()
        if now < self.yahoo_blocked_until:
            raise YFRateLimitError()

        if self.yahoo_last_request is not None:
            wait = self.yahoo_last_request + 2.0 - now
            if wait > 0:
                time.sleep(wait)

        try:
            return operation()
        except Exception as error:
            response = getattr(error, "response", None)
            retry_after = response.headers.get("Retry-After") if response is not None else None
            limited = isinstance(error, YFRateLimitError) or (
                response is not None and (response.status_code in {429, 503} or retry_after is not None)
            )
            if not limited:
                raise

            delay = max(RequestPolicy.retry_delay(retry_after, default=900.0), 2.0)
            self.yahoo_blocked_until = time.monotonic() + delay
            print(f"Yahoo Finance rate limit: deferring requests for {delay:.0f} seconds.")
            raise YFRateLimitError() from error
        finally:
            self.yahoo_last_request = time.monotonic()

    def get_article_body(self, url: str) -> str | None:
        """
        Fetches the English-language article body using trafilatura.

        Args:
            url (str): The URL of the article to fetch.

        Returns:
            str | None: The article body, or None if the article
                could not be fetched or validated.
        """

        try:
            response = self.request_policy.get_article(url)
            if response is None:
                return None

            body = trafilatura.extract(
                response.text,
                url=response.url,
                include_comments=False,
                include_tables=False,
                favor_precision=True
            )

            if not body or len(body.split()) < 100:
                return None

            if detect(body) != "en":
                return None

            return body

        except Exception as e:
            print(f"Error fetching article body from {url}: {e}")
            return None

    def get_stock_prices(self, ticker: str, start_date: str, end_date: str) -> dict | None:
        """
        Fetches historical stock prices for a given ticker and date interval.

        Args:
            ticker (str): The stock ticker to fetch prices for.
            start_date (str): The first date of the interval in YYYY-MM-DD format.
            end_date (str): The last date of the interval in YYYY-MM-DD format.

        Returns:
            dict | None: Historical price observations, or None if the
                prices could not be fetched.
        """

        try:
            data = yf.Ticker(ticker)
            currency = self._yahoo_request(lambda: data.get_fast_info()["currency"])

            # Yahoo Finance uses an exclusive end date
            end_exclusive = (pd.Timestamp(end_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")

            table = self._yahoo_request(lambda: data.history(
                start=start_date,
                end=end_exclusive,
                auto_adjust=False
            ))

            if table.empty:
                return {}

            price_observations = {}

            for date, row in table.iterrows():
                trading_date = date.strftime("%Y-%m-%d")

                price_observations[trading_date] = {
                    "opening_price": row["Open"],
                    "closing_price": row["Close"],
                    "low_price": row["Low"],
                    "high_price": row["High"],
                    "currency": currency
                }

            return price_observations

        except Exception as e:
            print(f"Error fetching stock prices for {ticker}: {e}")
            return None

    def get_stock_news(self, ticker: str, start_date: str, end_date: str, count: int = 200) -> dict | None:
        """
        Fetches stock news from Yahoo Finance across English regional feeds.

        Args:
            ticker (str): The stock ticker to fetch news for.
            start_date (str): The first publication date in YYYY-MM-DD format.
            end_date (str): The last publication date in YYYY-MM-DD format.
            count (int): Maximum number of articles requested per feed.

        Returns:
            dict | None: A dictionary containing unique article metadata,
                or None if all news requests failed.
        """

        regions = [
            ("en-US", "US"),
            ("en-GB", "GB"),
            ("en-CA", "CA"),
            ("en-AU", "AU")
        ]

        tabs = ["news", "all", "press releases"]

        original_lang = yf.config.locale.lang
        original_region = yf.config.locale.region

        news_dict = {}
        seen_urls = set()
        successful_requests = 0

        try:
            start = date.fromisoformat(start_date)
            end = date.fromisoformat(end_date)

            for language, region in regions:
                yf.config.locale.lang = language
                yf.config.locale.region = region

                data = yf.Ticker(ticker)

                for tab in tabs:
                    try:
                        top_k_news = self._yahoo_request(lambda: data.get_news(count=count, tab=tab))
                        successful_requests += 1

                        for article in top_k_news:
                            article_id = article.get("id")
                            content = article.get("content") or {}

                            finance = content.get("finance") or {}
                            premium = finance.get("premiumFinance") or {}

                            if premium.get("isPremiumNews", False):
                                continue

                            if content.get("contentType") not in {"STORY", "OUTLINK"}:
                                continue

                            title = content.get("title")
                            published = content.get("pubDate")

                            canonical_url = (content.get("canonicalUrl") or {}).get("url")
                            clickthrough_url = (content.get("clickThroughUrl") or {}).get("url")

                            url = canonical_url or clickthrough_url

                            if not all([article_id, title, published, url]):
                                continue

                            try:
                                date_object = datetime.fromisoformat(published)
                            except ValueError:
                                continue

                            if not start <= date_object.date() <= end:
                                continue

                            if article_id in news_dict or url in seen_urls:
                                continue

                            news_dict[article_id] = {
                                "uuid": article_id,
                                "headline": title,
                                "datePublished": date_object.strftime("%Y-%m-%d"),
                                "url": url,
                                "articleBody": None
                            }

                            seen_urls.add(url)

                    except YFRateLimitError:
                        # Stop all remaining feeds rather than retrying a limited service.
                        return None
                    except Exception as e:
                        print(f"Error fetching news for {ticker} ({region}, {tab}): {e}")

            if successful_requests == 0:
                return None

            return news_dict

        except Exception as e:
            print(f"Error fetching news articles for {ticker}: {e}")
            return None

        finally:
            yf.config.locale.lang = original_lang
            yf.config.locale.region = original_region
