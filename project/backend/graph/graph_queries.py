from rdflib import Graph, URIRef, Literal
from rdflib.namespace import XSD
from rdflib.query import Result


class GraphQueries:
    def __init__(self, graph: Graph):
        """
        Initializes the SPARQL query interface using an existing RDF graph.

        Args:
            graph (Graph): The RDFLib knowledge graph to query.
        """

        self.graph = graph

    def get_latest_trading_date(self, ticker: str) -> str | None:
        """
        Retrieves the latest trading date stored for a stock ticker.

        Args:
            ticker (str): The stock ticker to retrieve the latest date for.

        Returns:
            str | None: The latest trading date in YYYY-MM-DD format,
                or None if no price observations exist.
        """

        query = """
        PREFIX ex: <https://example.org/stocks/>

        SELECT (MAX(?date) AS ?latest_date)
        WHERE {
            ?listing ex:ticker ?ticker ;
                     ex:hasObservation ?observation .

            ?observation ex:tradingDate ?date .
        }
        """

        results = self.graph.query(query, initBindings={"ticker": Literal(ticker)})

        for row in results:
            if row.latest_date is not None:
                return str(row.latest_date)

        return None

    def has_annotation(self, company: URIRef, article: URIRef) -> bool:
        """
        Checks whether a news article has already been annotated
        for a specified company.

        Args:
            company (URIRef): The URI of the company.
            article (URIRef): The URI of the news article.

        Returns:
            bool: True if an annotation exists for the company
                and article, otherwise False.
        """

        query = """
        PREFIX oa: <http://www.w3.org/ns/oa#>

        ASK {
            ?annotation a oa:Annotation ;
                        oa:hasBody ?company ;
                        oa:hasTarget/oa:hasSource ?article .
        }
        """

        results = self.graph.query(
            query,
            initBindings={
                "company": company,
                "article": article
            }
        )

        return bool(results)

    def get_stock_prices(self, ticker: str, start_date: str, end_date: str) -> list[dict]:
        """
        Retrieves historical stock prices within a specified date interval.

        Both the start and end dates are inclusive.

        Args:
            ticker (str): The stock ticker to retrieve prices for.
            start_date (str): The first trading date in YYYY-MM-DD format.
            end_date (str): The last trading date in YYYY-MM-DD format.

        Returns:
            list[dict]: Historical price observations in chronological order.
        """

        query = """
        PREFIX ex: <https://example.org/stocks/>

        SELECT DISTINCT ?date ?currency ?open ?high ?low ?close
        WHERE {
            ?listing a ex:StockListing ;
                     ex:ticker ?ticker ;
                     ex:currency ?currency ;
                     ex:hasObservation ?observation .

            ?observation a ex:PriceObservation ;
                         ex:tradingDate ?date ;
                         ex:openPrice ?open ;
                         ex:highPrice ?high ;
                         ex:lowPrice ?low ;
                         ex:closePrice ?close .

            FILTER(?date >= ?start_date && ?date <= ?end_date)
        }
        ORDER BY ?date
        """

        results = self.graph.query(
            query,
            initBindings={
                "ticker": Literal(ticker),
                "start_date": Literal(start_date, datatype=XSD.date),
                "end_date": Literal(end_date, datatype=XSD.date)
            }
        )

        prices = []

        for row in results:
            prices.append({
                "date": str(row.date),
                "currency": str(row.currency),
                "opening_price": float(row.open),
                "high_price": float(row.high),
                "low_price": float(row.low),
                "closing_price": float(row.close)
            })

        return prices

    def get_stock_news(self, ticker: str, start_date: str, end_date: str) -> list[dict]:
        """
        Retrieves financially relevant news articles and their annotated
        passages within a specified date interval.

        Both the start and end dates are inclusive.

        Args:
            ticker (str): The stock ticker to retrieve news for.
            start_date (str): The first publication date in YYYY-MM-DD format.
            end_date (str): The last publication date in YYYY-MM-DD format.

        Returns:
            list[dict]: News articles containing their metadata and
                relevant passages, grouped by article.
        """

        query = """
        PREFIX ex: <https://example.org/stocks/>
        PREFIX oa: <http://www.w3.org/ns/oa#>
        PREFIX schema: <https://schema.org/>

        SELECT DISTINCT ?article ?headline ?date ?url ?exact ?body
        WHERE {
            ?company a ex:Company ;
                     ex:hasListing/ex:ticker ?ticker .

            ?annotation a oa:Annotation ;
                        oa:hasBody ?company ;
                        oa:hasTarget ?target .

            ?target oa:hasSource ?article ;
                    oa:hasSelector/oa:exact ?exact .

            ?article a schema:NewsArticle ;
                     schema:headline ?headline ;
                     schema:datePublished ?date ;
                     schema:url ?url ;
                     schema:articleBody ?body .

            BIND(SUBSTR(STR(?date), 1, 10) AS ?published_day)

            FILTER(?published_day >= ?start_date && ?published_day <= ?end_date)
        }
        ORDER BY ?date
        """

        results = self.graph.query(
            query,
            initBindings={
                "ticker": Literal(ticker),
                "start_date": Literal(start_date),
                "end_date": Literal(end_date)
            }
        )

        articles = {}
        article_bodies = {}

        for row in results:
            article_id = str(row.article)

            if article_id not in articles:
                articles[article_id] = {
                    "headline": str(row.headline),
                    "datePublished": str(row.date),
                    "url": str(row.url),
                    "passages": []
                }

                article_bodies[article_id] = str(row.body)

            articles[article_id]["passages"].append(str(row.exact))

        # Preserve the original order of passages within each article
        for article_id, article in articles.items():
            body = article_bodies[article_id]
            article["passages"].sort(key=lambda passage: body.find(passage))

        return list(articles.values())

    def query(self, sparql_query: str) -> Result:
        """
        Executes a custom SPARQL query against the knowledge graph.

        Args:
            sparql_query (str): The SPARQL query to execute.

        Returns:
            Result: The result of the SPARQL query.
        """

        return self.graph.query(sparql_query)