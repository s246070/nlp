from fastapi import FastAPI, HTTPException, Query
from dotenv import load_dotenv
from pathlib import Path
from openai import OpenAI
from datetime import date
from threading import Lock
import json
import requests
import os

from project.backend.graph.graph_queries import GraphQueries
from project.backend.ingestion.data_fetcher import DataFetcher
from project.backend.graph.stock_graph import StockGraph
from project.backend.llm.passage_extractor import PassageExtractor
from project.backend.ingestion.sync_state import SyncState
from project.backend.ingestion.graph_updater import GraphUpdater
from project.backend.llm.report_generator import ReportGenerator

load_dotenv()

app = FastAPI()

# Initialize the OpenAI client
api_key = os.getenv("CAMPUSAI_API_KEY")
extraction_model = os.getenv("CAMPUSAI_EXTRACTION_MODEL", "chat:think")
model = os.getenv("CAMPUSAI_MODEL", "chat:think")
api_url = os.getenv("CAMPUSAI_API_URL", "https://api.campusai.compute.dtu.dk/v1")

client = OpenAI(base_url=api_url, api_key=api_key)

# Define supported stocks
STOCKS = {
    "VWS.CO": "Vestas",
    "MAERSK-B.CO": "Maersk",
    "ENR.DE": "Siemens Energy"
}

PROJECT_START = date(2026, 9, 1)

# Define data paths
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
GRAPH_PATH = DATA_DIR / "stock_knowledge_graph.ttl"
SYNC_PATH = DATA_DIR / "sync_state.json"
HISTORICAL_NEWS_PATH = DATA_DIR / "final_company_news_coverage.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)

# Initialize the knowledge graph
stock_graph = StockGraph()

if GRAPH_PATH.exists():
    stock_graph.load(str(GRAPH_PATH))

# Initialize the SPARQL query interface
graph_queries = GraphQueries(stock_graph.graph)

print(f"Knowledge graph path: {GRAPH_PATH}")
print(f"Loaded triples: {len(stock_graph.graph)}")

# Initialize session
session = requests.Session()
session.headers.update({
    "User-Agent": "StockAnalyzer/1.0",
    "Accept": "application/json"
})

# Initialize backend components
data_fetcher = DataFetcher(session)
passage_extractor = PassageExtractor(client, extraction_model)
report_generator = ReportGenerator(client, model)
sync_state = SyncState(SYNC_PATH)

# Initialize the graph updater
graph_updater = GraphUpdater(
    data_fetcher=data_fetcher,
    stock_graph=stock_graph,
    graph_queries=graph_queries,
    passage_extractor=passage_extractor,
    sync_state=sync_state,
    graph_path=GRAPH_PATH
)

# Prevent simultaneous access to the knowledge graph
update_lock = Lock()


@app.post("/api/v1/update")
def update_graph(backfill: bool = Query(default=False)):
    """
    Updates the knowledge graph with stock prices and financial news
    for all supported companies.

    Args:
        backfill (bool): Whether to use previously collected historical
            news metadata instead of retrieving live news.

    Returns:
        dict: Statistics describing the knowledge graph update.

    Raises:
        HTTPException: If another graph operation is running or the
            historical dataset is unavailable during backfilling.
    """

    if not update_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another graph operation is running.")

    try:
        historical_news = {}

        if HISTORICAL_NEWS_PATH.exists():
            with HISTORICAL_NEWS_PATH.open("r", encoding="utf-8") as file:
                historical_news = json.load(file)

        elif backfill:
            raise HTTPException(status_code=404, detail="Historical news metadata not found.")

        today = date.today().isoformat()
        results = []
        errors = {}

        for ticker, company_name in STOCKS.items():

            try:
                news = {}

                # Include saved historical metadata to allow failed
                # historical articles to be retried during later updates.
                saved_articles = historical_news.get(ticker, {}).get("articles", {})

                for article in saved_articles.values():
                    article_id = article["uuid"] or article["url"]

                    news[article_id] = {
                        "uuid": article_id,
                        "headline": article["headline"],
                        "datePublished": article["datePublished"][:10],
                        "url": article["url"],
                        "articleBody": None
                    }

                if not backfill:
                    live_news = data_fetcher.get_stock_news(ticker, PROJECT_START.isoformat(), today)

                    if live_news is None:
                        errors[ticker] = "Live news retrieval failed."
                    else:
                        news.update(live_news)

                if backfill and ticker not in historical_news:
                    errors[ticker] = "Historical news metadata not found for ticker."
                    continue

                result = graph_updater.update_company(
                    ticker=ticker,
                    company_name=company_name,
                    start_date=PROJECT_START.isoformat(),
                    end_date=today,
                    news=news
                )

                results.append(result)

            except Exception as e:
                print(f"Error updating {ticker}: {e}")
                errors[ticker] = str(e)

        failed_articles = sum(result["news"]["failed"] for result in results)

        if not results:
            status = "failed"
        elif errors or failed_articles:
            status = "partial"
        else:
            status = "completed"

        print(f"Graph saved to: {GRAPH_PATH}")
        print(f"Total triples: {len(stock_graph.graph)}")

        return {
            "status": status,
            "companies": list(STOCKS.values()),
            "results": results,
            "errors": errors,
            "triples": len(stock_graph.graph)
        }

    finally:
        update_lock.release()


@app.get("/api/v1/reports/{ticker}")
def get_reports(ticker: str, start_date: date, end_date: date):
    """
    Generates a financial report for a selected company and date interval.

    Args:
        ticker (str): The stock ticker of the selected company.
        start_date (date): The first date of the analysis interval.
        end_date (date): The last date of the analysis interval.

    Returns:
        dict: Historical stock prices, calculated price statistics,
            relevant news, source references and an LLM-generated report.

    Raises:
        HTTPException: If the ticker or requested date interval is invalid,
            the knowledge graph is unavailable, no data is available,
            or report generation fails.
    """

    ticker = ticker.upper()

    if ticker not in STOCKS:
        raise HTTPException(status_code=404, detail="Stock ticker not supported.")

    if start_date < PROJECT_START:
        raise HTTPException(status_code=400, detail="Data is only supported from September 1, 2026.")

    if end_date > date.today():
        raise HTTPException(status_code=400, detail="End date cannot be in the future.")

    if start_date > end_date:
        raise HTTPException(status_code=400, detail="Start date must precede or equal end date.")

    if not update_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another graph operation is running.")

    try:
        prices = graph_queries.get_stock_prices(ticker, start_date.isoformat(), end_date.isoformat())
        news = graph_queries.get_stock_news(ticker, start_date.isoformat(), end_date.isoformat())

    finally:
        update_lock.release()

    if not prices and not news:
        raise HTTPException(status_code=404, detail="No data available for the requested interval.")

    report_data = {
        "company": STOCKS[ticker],
        "ticker": ticker,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "prices": prices,
        "news": news
    }

    try:
        return report_generator.generate_report(report_data)

    except Exception as e:
        print(f"Error generating report for {ticker}: {e}")
        raise HTTPException(status_code=500, detail="Financial report generation failed.")