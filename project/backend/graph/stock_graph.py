from rdflib import Graph, Namespace, URIRef, Literal, BNode
from rdflib.namespace import RDF, XSD
from urllib.parse import quote
from decimal import Decimal
from datetime import datetime


class StockGraph:
    def __init__(self):
        """
        Initializes the RDF graph and binds the namespaces used
        in the stock knowledge graph.
        """
        self.graph = Graph()

        self.EX = Namespace("https://example.org/stocks/")
        self.OA = Namespace("http://www.w3.org/ns/oa#")
        self.SCHEMA = Namespace("https://schema.org/")

        self.graph.bind("ex", self.EX)
        self.graph.bind("oa", self.OA)
        self.graph.bind("schema", self.SCHEMA)
        self.graph.bind("xsd", XSD)

        self.COMPANY = Namespace("https://example.org/stocks/company/")
        self.LISTING = Namespace("https://example.org/stocks/listing/")

        self.graph.bind("company", self.COMPANY)
        self.graph.bind("listing", self.LISTING)

    def add_company(self, company_id: str) -> URIRef:
        """
        Adds a company to the knowledge graph.

        Args:
            company_id (str): A unique identifier for the company.

        Returns:
            URIRef: The URI of the company.
        """

        company = self.COMPANY[f"{quote(company_id, safe='')}"]

        self.graph.add((company, RDF.type, self.EX.Company))

        return company

    def add_stock_listing(self, company: URIRef, ticker: str, currency: str) -> URIRef:
        """
        Adds a stock listing to the knowledge graph and associates
        it with a company.

        Args:
            company (URIRef): The URI of the company.
            ticker (str): The ticker symbol of the stock.
            currency (str): The currency in which the stock is traded.

        Returns:
            URIRef: The URI of the stock listing.
        """

        listing = self.LISTING[f"{quote(ticker, safe='')}"]

        self.graph.add((listing, RDF.type, self.EX.StockListing))
        self.graph.add((company, self.EX.hasListing, listing))
        self.graph.add((listing, self.EX.ticker, Literal(ticker)))
        self.graph.add((listing, self.EX.currency, Literal(currency)))

        return listing

    def add_price_observation(
        self,
        listing: URIRef,
        trading_date: str,
        open_price: float,
        high_price: float,
        low_price: float,
        close_price: float
    ) -> URIRef:
        """
        Adds a historical price observation to a stock listing.

        Args:
            listing (URIRef): The URI of the stock listing.
            trading_date (str): The trading date in YYYY-MM-DD or YYYY/MM/DD format.
            open_price (float): The opening price of the stock.
            high_price (float): The highest price during the trading day.
            low_price (float): The lowest price during the trading day.
            close_price (float): The closing price of the stock.

        Returns:
            URIRef: The URI of the price observation.
        """

        trading_date = trading_date.replace("/", "-")
        observation = URIRef(f"{listing}_{trading_date}")

        self.graph.add((observation, RDF.type, self.EX.PriceObservation))
        self.graph.add((listing, self.EX.hasObservation, observation))
        self.graph.add((observation, self.EX.tradingDate, Literal(trading_date, datatype=XSD.date)))

        prices = {
            self.EX.openPrice: open_price,
            self.EX.highPrice: high_price,
            self.EX.lowPrice: low_price,
            self.EX.closePrice: close_price
        }

        for predicate, price in prices.items():
            self.graph.set((observation, predicate, Literal(Decimal(str(price)), datatype=XSD.decimal)))

        return observation

    def add_news_article(
        self,
        headline: str,
        date_published: str,
        url: str,
        article_body: str
    ) -> URIRef:
        """
        Adds a news article to the knowledge graph using Schema.org.

        Args:
            headline (str): The headline of the news article.
            date_published (str): The publication date or ISO 8601 timestamp.
            url (str): The canonical URL of the news article.
            article_body (str): The extracted body of the news article.

        Returns:
            URIRef: The URI of the news article.
        """

        article = URIRef(url)
        date_published = date_published.replace("/", "-")

        if len(date_published) == 10:
            date = Literal(date_published, datatype=XSD.date)
        else:
            date = Literal(date_published, datatype=XSD.dateTime)

        self.graph.add((article, RDF.type, self.SCHEMA.NewsArticle))
        self.graph.set((article, self.SCHEMA.headline, Literal(headline)))
        self.graph.set((article, self.SCHEMA.datePublished, date))
        self.graph.set((article, self.SCHEMA.url, URIRef(url)))
        self.graph.set((article, self.SCHEMA.articleBody, Literal(article_body)))

        return article

    def add_annotation(
        self,
        company: URIRef,
        article: URIRef,
        exact: str,
        prefix: str | None = None
    ) -> BNode:
        """
        Annotates a passage from a news article and associates
        it with a company using the Open Annotation vocabulary.

        Args:
            company (URIRef): The URI of the company mentioned in the passage.
            article (URIRef): The URI of the source news article.
            exact (str): The exact text of the selected passage.
            prefix (str | None): The text immediately preceding the passage.
                Defaults to None.

        Returns:
            BNode: The blank node representing the annotation.
        """

        annotation = BNode()
        passage = BNode()
        selector = BNode()

        self.graph.add((annotation, RDF.type, self.OA.Annotation))
        self.graph.add((annotation, self.OA.hasBody, company))
        self.graph.add((annotation, self.OA.hasTarget, passage))

        self.graph.add((passage, self.OA.hasSource, article))
        self.graph.add((passage, self.OA.hasSelector, selector))

        self.graph.add((selector, RDF.type, self.OA.TextQuoteSelector))
        self.graph.add((selector, self.OA.exact, Literal(exact)))

        if prefix is not None:
            self.graph.add((selector, self.OA.prefix, Literal(prefix)))

        return annotation

    def save(self, filepath: str = "stock_graph.ttl") -> None:
        """
        Serializes the knowledge graph to a Turtle file using
        the defined namespace prefixes.

        Args:
            filepath (str): The destination path of the Turtle file.
        """

        self.graph.serialize(destination=filepath, format="turtle")

    def load(self, filepath: str = "stock_graph.ttl") -> None:
        """
        Loads triples from a Turtle file into the existing knowledge graph.

        Args:
            filepath (str): The path to the Turtle file.
                Defaults to "stock_graph.ttl".
        """

        self.graph.parse(filepath, format="turtle")