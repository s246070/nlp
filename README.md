# Stock Analyzer

Stock Analyzer is a knowledge graph-based financial analysis tool developed for an academic NLP project. It combines historical stock prices and financially relevant news to generate evidence-based financial reports for a selected company and date interval.

## Supported companies

| Company | Ticker | Currency |
| --- | --- | --- |
| Vestas | `VWS.CO` | DKK |
| Maersk | `MAERSK-B.CO` | DKK |
| Siemens Energy | `ENR.DE` | EUR |

Historical data is supported from September 1, 2026.

## How it works

1. Yahoo Finance provides historical stock prices and news metadata. Article bodies are extracted using Trafilatura.
2. CampusAI (`chat:think`) extracts financially relevant, verbatim passages from English-language news articles.
3. Stock prices, news articles and passage annotations are stored in an RDF knowledge graph using RDFLib and the Web Annotation model.
4. SPARQL retrieves evidence for the selected company and date interval. Price statistics are calculated in Python, and an LLM generates a financial report with references to the news evidence.
5. A Streamlit frontend displays the report, historical closing prices and supporting sources.

## Installation and usage

Docker and Docker Compose are required for the containerized setup.

Clone the repository, navigate to its root and create the environment file:

```bash
cp .env.example .env
```

Set `CAMPUSAI_API_KEY` in `.env` to a valid CampusAI API key. The default model for extraction and report generation is `chat:think`.
If excraction is slow `CAMPUSAI_EXTRACTION_MODEL` can alternatively be set to `chat` but this might result in extractions of lower quality. (Do This at your own risk!)

Ensure that `project/data/` contains the supplied knowledge graph, synchronization state and historical news metadata. Start the application:

```bash
docker compose up --build
```

- Frontend: http://localhost:8501
- FastAPI documentation: http://localhost:8000/docs

Select a company and date interval, then click **Generate report**. To retrieve new prices and news, use **Update knowledge graph**. Report generation does not automatically update the graph.

Stop the application with:

```bash
docker compose down
```

The data directory is mounted from the host, so graph updates persist across container restarts. The backend uses a single worker to maintain consistent access to the in-memory graph.

## Project structure

```text
project/
├── backend/
│   ├── main.py          # FastAPI endpoints
│   ├── graph/           # RDF graph and SPARQL queries
│   ├── ingestion/       # Data retrieval and synchronization
│   └── llm/             # Passage extraction, reports and prompts
├── frontend/            # Streamlit application
└── data/                # Knowledge graph and synchronization files
```

## API endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/api/v1/reports/{ticker}` | Generate a report using `start_date` and `end_date` (YYYY-MM-DD). |
| POST | `/api/v1/update` | Update prices and news for all supported companies. Use `backfill=true` to process saved historical news metadata instead of fetching live news. |

### Unit tests

The project includes a pytest suite covering RDF graph construction, SPARQL queries, passage extraction, financial statistics, data retrieval and graph synchronization.

External services are mocked, allowing the tests to run without API credentials or access to external services.

Install the development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Run the unit tests from the repository root:

```bash
python -m pytest project/tests/unit/ -v
```

### Knowledge Graph Representation

The knowledge graph combines historical stock price
observations with financially relevant passages from
news articles using a custom stock vocabulary,
Schema.org and the Web Annotation vocabulary.

![Knowledge graph representation](project/docs/knowledge_graph.png)

## Limitations

News coverage is limited by Yahoo Finance availability and access to external publishers. Duplicate articles and imperfect passage extraction may affect the evidence, and generated reports can contain numerical or interpretive errors. Stock price changes are based on unadjusted closing prices and exclude dividends. The tool is an academic prototype and is not intended as investment advice.
