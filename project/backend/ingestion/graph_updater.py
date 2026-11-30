import math
from pathlib import Path
from datetime import date
from rdflib import URIRef

from project.backend.ingestion.data_fetcher import DataFetcher
from project.backend.graph.stock_graph import StockGraph
from project.backend.graph.graph_queries import GraphQueries
from project.backend.llm.passage_extractor import PassageExtractor
from project.backend.ingestion.sync_state import SyncState


class GraphUpdater:
    def __init__(
        self,
        data_fetcher: DataFetcher,
        stock_graph: StockGraph,
        graph_queries: GraphQueries,
        passage_extractor: PassageExtractor,
        sync_state: SyncState,
        graph_path: str | Path
    ):
        self.data_fetcher = data_fetcher
        self.stock_graph = stock_graph
        self.graph_queries = graph_queries
        self.passage_extractor = passage_extractor
        self.sync_state = sync_state
        self.graph_path = Path(graph_path)

    def save(self) -> None:
        """
        Persists the knowledge graph and synchronization state.
        """

        self.graph_path.parent.mkdir(parents=True, exist_ok=True)

        temporary_path = self.graph_path.with_suffix(".tmp")

        self.stock_graph.save(str(temporary_path))
        temporary_path.replace(self.graph_path)

        self.sync_state.save()

    def update_stock_prices(self, ticker: str, company: URIRef, start_date: str, end_date: str) -> int:
        """
        Retrieves and stores historical stock price observations.

        Args:
            ticker (str): The stock ticker.
            company (URIRef): The company URI in the knowledge graph.
            start_date (str): The first trading date to retrieve.
            end_date (str): The last trading date to retrieve.

        Returns:
            int: The number of price observations written.
        """

        prices = self.data_fetcher.get_stock_prices(ticker, start_date, end_date)

        if prices is None:
            raise RuntimeError(f"Failed to fetch stock prices for {ticker}.")

        if not prices:
            return 0

        currency = next(iter(prices.values()))["currency"]
        listing = self.stock_graph.add_stock_listing(company, ticker, currency)

        updated = 0

        for trading_date, observation in prices.items():

            values = [
                observation["opening_price"],
                observation["high_price"],
                observation["low_price"],
                observation["closing_price"]
            ]

            if not all(math.isfinite(value) for value in values):
                continue

            self.stock_graph.add_price_observation(
                listing=listing,
                trading_date=trading_date,
                open_price=float(observation["opening_price"]),
                high_price=float(observation["high_price"]),
                low_price=float(observation["low_price"]),
                close_price=float(observation["closing_price"])
            )

            updated += 1

        return updated

    def update_stock_news(self, ticker: str, company_name: str, company: URIRef, news: dict) -> dict:
        """
        Processes previously unprocessed news articles.

        Args:
            ticker (str): The stock ticker.
            company_name (str): The name of the company.
            company (URIRef): The company URI in the knowledge graph.
            news (dict): The article metadata to process.

        Returns:
            dict: Statistics describing the processing results.
        """

        statistics = {
            "processed": 0,
            "irrelevant": 0,
            "skipped": 0,
            "failed": 0,
            "passages": 0
        }

        articles = sorted(news.values(), key=lambda article: article["datePublished"])

        for article_data in articles:

            article_id = article_data["uuid"]
            article_url = article_data["url"]

            if self.sync_state.is_processed(ticker, article_id):
                statistics["skipped"] += 1
                continue

            if self.graph_queries.has_annotation(company, URIRef(article_url)):
                self.sync_state.mark_processed(ticker, article_id, "processed")
                statistics["skipped"] += 1
                continue

            print(f"Processing {company_name}: {article_data['headline']}")

            try:
                article_body = self.data_fetcher.get_article_body(article_url)

                if not article_body:
                    statistics["failed"] += 1
                    continue

                passages = self.passage_extractor.extract_passages(
                    company=company_name,
                    headline=article_data["headline"],
                    article_body=article_body
                )

            except Exception as e:
                print(f"Error processing article {article_id}: {e}")
                statistics["failed"] += 1
                continue

            if not passages:
                self.sync_state.mark_processed(ticker, article_id, "irrelevant")
                statistics["irrelevant"] += 1
                self.save()
                continue

            article = self.stock_graph.add_news_article(
                headline=article_data["headline"],
                date_published=article_data["datePublished"],
                url=article_url,
                article_body=article_body
            )

            for passage in passages:
                self.stock_graph.add_annotation(
                    company=company,
                    article=article,
                    exact=passage["exact"],
                    prefix=passage["prefix"]
                )

            self.sync_state.mark_processed(ticker, article_id, "processed")

            statistics["processed"] += 1
            statistics["passages"] += len(passages)

            self.save()

        self.save()

        return statistics

    def update_company(self, ticker: str, company_name: str, start_date: str, end_date: str, news: dict | None = None) -> dict:
        """
        Updates the stock prices and news articles for a company.

        Args:
            ticker (str): The stock ticker.
            company_name (str): The company name.
            start_date (str): The first date of the update interval.
            end_date (str): The last date of the update interval.
            news (dict | None): Optional previously collected article metadata.

        Returns:
            dict: Statistics describing the company update.
        """

        if date.fromisoformat(start_date) > date.fromisoformat(end_date):
            raise ValueError("Start date must not be after end date.")

        company = self.stock_graph.add_company(company_name)

        price_count = self.update_stock_prices(ticker, company, start_date, end_date)

        self.save()

        if news is None:
            news = self.data_fetcher.get_stock_news(ticker, start_date, end_date)

        if news is None:
            raise RuntimeError(f"Failed to fetch news for {ticker}.")

        news = {
            article_id: article
            for article_id, article in news.items()
            if start_date <= article["datePublished"][:10] <= end_date
        }

        news_statistics = self.update_stock_news(ticker, company_name, company, news)

        return {
            "ticker": ticker,
            "company": company_name,
            "price_observations": price_count,
            "news": news_statistics
        }