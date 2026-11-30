# Unit Tests

The unit tests validate the core backend components of Stock Analyzer using pytest. External services are mocked, and temporary files and isolated RDF graphs are used to ensure reproducible testing without modifying the application's persistent data.

## Test coverage

| Test file | Purpose |
| --- | --- |
| `test_stock_graph.py` | Validates RDF construction, price observations, news annotations and Turtle serialization. |
| `test_graph_queries.py` | Validates SPARQL retrieval, company filtering, date intervals and passage ordering. |
| `test_passage_extractor.py` | Validates verbatim passage extraction, duplicate removal, prefix extraction and invalid LLM responses. |
| `test_report_generator.py` | Validates financial statistics, evidence preparation, source identifiers and report generation. |
| `test_sync_state.py` | Validates article processing status and persistent synchronization state. |
| `test_data_fetcher.py` | Validates stock price retrieval, news filtering, article extraction and external-service error handling. |
| `test_graph_updater.py` | Validates graph updates, duplicate prevention, retry eligibility and data persistence. |
| `test_request_policy.py` | Validates robots.txt compliance, request pacing, redirects and Retry-After handling. |

## Running the tests

Install the development dependencies from the repository root:

```bash
python -m pip install -r requirements-dev.txt
```

Run the complete unit test suite:

```bash
python -m pytest project/tests/unit/ -v
```

No API credentials, internet connection or running Docker containers are required.

## Testing limitations

The tests validate deterministic software behaviour and the handling of external responses. They do not measure the semantic quality of LLM-generated passages or financial reports, which is evaluated separately through qualitative analysis.