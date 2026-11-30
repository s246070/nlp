# Stock Analyzer

Stock Analyzer is a knowledge graph-based financial analysis tool developed for an academic NLP project. It combines historical stock prices and financially relevant news to generate evidence-based financial reports for a selected company and date interval. The project integrates natural language processing, large language models (LLMs) and semantic knowledge representation in a Python-based web service.

## Supported companies

| Company | Ticker | Currency |
| --- | --- | --- |
| Vestas | `VWS.CO` | DKK |
| Maersk | `MAERSK-B.CO` | DKK |
| Siemens Energy | `ENR.DE` | EUR |

Historical data is supported from September 1, 2026.

## System architecture

The application consists of a FastAPI backend and a Streamlit frontend, deployed as separate services using Docker Compose. The frontend communicates with the backend through REST endpoints. The backend maintains an in-memory RDF graph backed by persistent Turtle and JSON files.

### Data processing pipeline

1. Yahoo Finance (`yfinance`) provides historical stock prices and news metadata. News is collected across English-language regional feeds, filtered by publication date and content type, and deduplicated by article identifier and URL. Premium news is excluded.
2. Article bodies are extracted using Trafilatura and filtered using `langdetect` to retain English-language articles with sufficient text.
3. CampusAI (`chat:think`) extracts financially relevant passages for the selected company using structured output. Passages are checked against the original article body to ensure they are verbatim, deduplicated and stored in their original order with preceding context.
4. Stock prices, news articles and passage annotations are stored in an RDF knowledge graph using RDFLib. The synchronization state prevents repeated processing of accepted and irrelevant articles, while failed articles remain eligible for retry.
5. SPARQL retrieves price observations and annotated news for a requested company and inclusive date interval. Financial statistics are calculated deterministically in Python, and an LLM generates a financial report based on the retrieved evidence, with source references.
6. The Streamlit frontend displays the report, interactive historical closing price chart and supporting news passages and links.

Stock prices are stored directly in the knowledge graph without LLM processing. Report generation and graph updates are separate operations.

### Knowledge graph representation

The knowledge graph combines historical stock price observations with financially relevant passages from news articles using a custom stock vocabulary, Schema.org and the Web Annotation vocabulary.

Companies are linked to stock listings and daily price observations. Each news annotation links a company to an article through a passage target and an `oa:TextQuoteSelector`, which stores the exact passage and its preceding context. This allows relevant passages to be retrieved for individual companies while preserving their original sources.

![Knowledge graph representation](project/docs/knowledge_graph.png)

## Dataset

The supplied dataset is based on historical stock prices and news metadata collected through Yahoo Finance, with article text retrieved from the original publishers. The following files are provided in `project/data/`:

| File | Description |
| --- | --- |
| `stock_knowledge_graph.ttl` | RDF graph containing companies, listings, daily OHLC prices, news articles and passage annotations. |
| `final_company_news_coverage.json` | Previously collected news metadata containing 216 candidate article records across the three tickers. |
| `sync_state.json` | Persistent processing status for previously processed articles. |

The dataset snapshot from November 30, 2026 contains 6,787 RDF triples, covering stock prices from September 1 to November 30 and annotated news published from September 1 to November 29, 2026.

| Company | Price observations | News articles | Passage annotations |
| --- | ---: | ---: | ---: |
| Vestas | 65 | 27 | 95 |
| Maersk | 65 | 78 | 331 |
| Siemens Energy | 65 | 43 | 158 |
| Total | 195 | 148* | 584 |

*There are 147 distinct news article resources in the graph; one article is associated with two companies. Different URLs may also represent syndicated or duplicated content. These statistics describe the supplied snapshot and may change after a graph update.*

The pre-populated graph allows reports to be generated without repeating the historical ingestion process. Report generation still requires access to CampusAI.

## Installation and usage

Docker and Docker Compose are required for the containerized setup. Clone or extract the repository, navigate to its root and create the environment file:

```bash
cp .env.example .env
```

Configure `.env` as follows, replacing the placeholder with a valid CampusAI API key:

```dotenv
CAMPUSAI_API_KEY=your_api_key
CAMPUSAI_API_URL=https://api.campusai.compute.dtu.dk/v1
CAMPUSAI_EXTRACTION_MODEL=chat:think
CAMPUSAI_MODEL=chat:think
```

The API key is loaded via `python-dotenv` and supplied to the backend at runtime. The `.env` file must not be committed to the repository.

The recommended model for both extraction and report generation is `chat:think`. If extraction is too slow, `CAMPUSAI_EXTRACTION_MODEL` can alternatively be set to `chat`, potentially at the expense of extraction quality.

Ensure that `project/data/` contains the supplied knowledge graph, synchronization state and historical news metadata. Start the application:

```bash
docker compose up --build
```

- Frontend: http://localhost:8501
- FastAPI documentation: http://localhost:8000/docs

Select a company and date interval, then click **Generate report**. To retrieve new prices and news, use **Update knowledge graph**. Report generation does not automatically update the graph. Reports use the currently available evidence, and updates may take time depending on the number of unprocessed articles.

Stop the application with:

```bash
docker compose down
```

The data directory is mounted from the host, so graph updates persist across container restarts. The backend uses a single worker and a lock to coordinate access to the in-memory graph. The frontend communicates with the backend using the Docker Compose service address.

## Project structure

```text
project/
├── backend/
│   ├── main.py          # FastAPI endpoints
│   ├── graph/           # RDF graph and SPARQL queries
│   ├── ingestion/       # Data retrieval and synchronization
│   └── llm/             # Passage extraction, reports and prompts
├── frontend/            # Streamlit application
├── data/                # Knowledge graph and synchronization files
├── docs/                # Knowledge graph diagram
└── tests/unit/          # Automated unit tests
```

## API endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/api/v1/reports/{ticker}` | Generate a report using `start_date` and `end_date` (YYYY-MM-DD, inclusive). Returns prices, statistics, news evidence and a generated summary. |
| POST | `/api/v1/update` | Update prices and news for all supported companies. Returns processing statistics and graph size. Use `backfill=true` to process saved historical news metadata instead of fetching live news metadata; prices are still fetched. |

Example requests:

```bash
curl "http://localhost:8000/api/v1/reports/VWS.CO?start_date=2026-11-09&end_date=2026-11-13"
curl -X POST "http://localhost:8000/api/v1/update"
```

The update endpoint may return a `partial` status when some external data cannot be retrieved or processed. Concurrent graph operations may return HTTP 409. Interactive API documentation is available at `/docs`.

## Evaluation and results

### Unit tests

The project includes a pytest suite covering all seven core backend components: RDF graph construction, SPARQL queries, passage extraction, report generation and financial statistics, data retrieval, synchronization state and graph updates.

External services are mocked, allowing the tests to run without API credentials or network access. Temporary files and isolated graphs prevent modifications to the supplied dataset.

Install the development dependencies (Python 3.12 was used during development):

```bash
python -m pip install -r requirements-dev.txt
```

Run the unit tests from the repository root:

```bash
python -m pytest project/tests/unit/ -v
```

**Result:** All 43 tests passed in 4.30 seconds using Python 3.12.3 and pytest 9.2.0, with one non-fatal RDFLib/pytest namespace warning. The tests validate the implemented software behavior, not the factual accuracy of live LLM responses.

### Qualitative evaluation

End-to-end reports were generated for all three companies over selected one-week intervals, followed by a longer Maersk report covering September 1 to November 27, 2026. The reports were reviewed against the retrieved passages and calculated price statistics.

| Company | Evaluation interval | Retrieved news records | Closing price change |
| --- | --- | ---: | ---: |
| Vestas | Nov 9–13, 2026 | 3 | -6.01% |
| Maersk | Nov 2–6, 2026 | 16 | -11.74% |
| Siemens Energy | Nov 9–13, 2026 | 10 | +5.79% |
| Maersk | Sep 1–Nov 27, 2026 | 75 | -7.82% |

These price changes are calculated from the first and last available closing prices in each interval; they are not measures of model accuracy.

The reports successfully combined historical price movements with relevant news, financial developments and references to the supporting passages. However, manual review also identified numerical inaccuracies in the interpretation of financial guidance, temporal inconsistencies and overly confident causal explanations of price movements. The system prompt was subsequently refined to emphasize numerical accuracy, analytical precision, source attribution and uncertainty.

The longer Maersk evaluation demonstrated that the pipeline could process a substantially larger evidence set and produce a coherent report, although some interpretive errors remained. No formal extraction precision/recall, controlled comparison of prompt versions or comprehensive factual accuracy benchmark was established.

## Limitations

News coverage is limited by Yahoo Finance availability and access to external publishers. Duplicate articles, inaccessible article bodies, and imperfect passage extraction may affect the evidence. Moreover the database only has data dating back to september 2026 and is only usable for three companies, Maersk, Vestas and Siemens Energy. Stock price changes are based on unadjusted closing prices and exclude dividends.

### External services
    
The ingestion pipeline sets a custom User-Agent for direct publisher requests, excludes premium news, handles request failures and avoids unnecessary repeat processing. In the reviewed implementation, explicit `robots.txt` checks, `Retry-After` handling and request pacing were not yet implemented; compliance with publisher and Yahoo Finance access policies must be ensured before further automated collection. Redistribution of stored article bodies and financial data is subject to the applicable source terms and permissions.

## AI statement

Generative AI was used to assist with the development of this project and the preparation and revision of its report and documentation. This included suggestions for system architecture, code implementation, debugging, prompt design, automated unit tests and written explanations of the methodology and results. AI-generated material was reviewed and adapted during development, and the implemented functionality was evaluated through local tests and manual inspection of generated reports.

Separately, CampusAI is used as a component of the application itself for financial passage extraction and evidence-grounded report generation. Its role and limitations are described in the architecture and evaluation sections above.
