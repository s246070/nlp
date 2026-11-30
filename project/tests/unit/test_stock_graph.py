from decimal import Decimal

from rdflib import Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDF, XSD

from project.backend.graph.stock_graph import StockGraph


def test_company_and_listing():
    graph = StockGraph()
    company = graph.add_company("Siemens Energy")
    listing = graph.add_stock_listing(company, "ENR.DE", "EUR")

    assert company == URIRef("https://example.org/stocks/company/Siemens%20Energy")
    assert (company, RDF.type, graph.EX.Company) in graph.graph
    assert (company, graph.EX.hasListing, listing) in graph.graph
    assert (listing, RDF.type, graph.EX.StockListing) in graph.graph
    assert (listing, graph.EX.ticker, Literal("ENR.DE")) in graph.graph
    assert (listing, graph.EX.currency, Literal("EUR")) in graph.graph


def test_price_observation_normalizes_date_and_updates_existing_prices():
    graph = StockGraph()
    listing = graph.add_stock_listing(graph.add_company("Vestas"), "VWS.CO", "DKK")
    observation = graph.add_price_observation(listing, "2026/09/01", 100, 110, 95, 105)
    count = len(graph.graph)
    updated = graph.add_price_observation(listing, "2026-09-01", 101, 111, 96, 106)

    assert updated == observation
    assert len(graph.graph) == count
    assert (listing, graph.EX.hasObservation, observation) in graph.graph
    assert (observation, RDF.type, graph.EX.PriceObservation) in graph.graph
    assert graph.graph.value(observation, graph.EX.tradingDate) == Literal("2026-09-01", datatype=XSD.date)
    for predicate, expected in [(graph.EX.openPrice, 101), (graph.EX.highPrice, 111),
                                (graph.EX.lowPrice, 96), (graph.EX.closePrice, 106)]:
        values = list(graph.graph.objects(observation, predicate))
        assert len(values) == 1
        assert values[0].datatype == XSD.decimal
        assert values[0].toPython() == Decimal(expected)


def test_article_and_annotation_structure():
    graph = StockGraph()
    company = graph.add_company("Vestas")
    url = "https://example.com/news/1"
    article = graph.add_news_article("New order", "2026-09-02", url, "Today: Vestas won an order.")
    annotation = graph.add_annotation(company, article, "Vestas won an order.", "Today: ")

    assert article == URIRef(url)
    assert (article, RDF.type, graph.SCHEMA.NewsArticle) in graph.graph
    assert graph.graph.value(article, graph.SCHEMA.headline) == Literal("New order")
    assert graph.graph.value(article, graph.SCHEMA.datePublished).datatype == XSD.date
    assert graph.graph.value(article, graph.SCHEMA.url) == URIRef(url)
    assert graph.graph.value(article, graph.SCHEMA.articleBody) == Literal("Today: Vestas won an order.")
    assert (annotation, RDF.type, graph.OA.Annotation) in graph.graph
    assert (annotation, graph.OA.hasBody, company) in graph.graph
    target = graph.graph.value(annotation, graph.OA.hasTarget)
    selector = graph.graph.value(target, graph.OA.hasSelector)
    assert (target, graph.OA.hasSource, article) in graph.graph
    assert (selector, RDF.type, graph.OA.TextQuoteSelector) in graph.graph
    assert graph.graph.value(selector, graph.OA.exact) == Literal("Vestas won an order.")
    assert graph.graph.value(selector, graph.OA.prefix) == Literal("Today: ")


def test_turtle_roundtrip(tmp_path):
    graph = StockGraph()
    company = graph.add_company("Vestas")
    article = graph.add_news_article("Order", "2026-09-02T12:00:00+00:00", "https://example.com/1", "Vestas won an order.")
    graph.add_annotation(company, article, "Vestas won an order.")
    path = tmp_path / "graph.ttl"
    graph.save(str(path))

    restored = StockGraph()
    restored.load(str(path))
    assert isomorphic(graph.graph, restored.graph)
