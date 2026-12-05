# Delay Copilot

A backend that takes a flight number and date, gathers evidence about the flight, and works out why it was delayed. The longer-term goal is to also decide what the passenger is owed and draft the claim email.

> **Project status:** work in progress. Delay diagnosis and its evaluation are built. Passenger-rights rules, claim drafting and the demo page are not. The current LLM classifier **does not beat a simple rules baseline** (see [Results](#results)).

For a detailed walkthrough of the design, code and evaluation, read [PROJECT_EXPLAINED.md](PROJECT_EXPLAINED.md).

## How it works

```mermaid
flowchart LR
    A[resolve_flight] --> B[gather_evidence]
    B --> C[freeze_snapshot]
    C --> D[classify_cause]
    D --> E[trace_propagation]
    E -.planned.-> F[resolve_jurisdiction] -.-> G[check_entitlement] -.-> H[draft_claim]
```

1. **Resolve** the flight and its aircraft tail number.
2. **Gather** up to three earlier legs of the same aircraft, plus airport weather.
3. **Freeze** the evidence into a content-hashed snapshot.
4. **Classify** the cause with an LLM that sees only the snapshot and must cite paths that exist in it.
5. **Trace** a late-aircraft delay back through earlier legs to find where it started.

The pipeline is a fixed LangGraph state machine with PostgreSQL checkpoints, so an interrupted diagnosis resumes where it stopped.

## Feature status

| Area | Status |
|---|---|
| Evidence tools, caching and retries | Built |
| Diagnosis pipeline with crash recovery | Built, run on historical BTS data |
| REST API with live progress stream | Built |
| Backtest with leakage guard and three baselines | Built |
| Live flight data (AeroDataBox) | Written from the published API description, **not verified live** |
| Langfuse tracing | Wired, **not verified** |
| Docker Compose and Dockerfile | Written, **never run** |
| Passenger-rights retrieval and rule engines | Not built (regulation texts collected) |
| Claim drafting and demo page | Not built |

## Setup

### Tests and checks

Needs [uv](https://docs.astral.sh/uv/). No database, API keys or network calls are used by the tests.

```bash
git clone https://github.com/Sahojit/capstone-project.git
cd capstone-project
uv sync
uv run pytest -q
uv run ruff check .
uv run mypy
```

### Run the API locally

Needs PostgreSQL with the [pgvector](https://github.com/pgvector/pgvector) extension and [Ollama](https://ollama.com). Redis is optional; without it the health check reports `degraded`.

```bash
cp .env.example .env
```

In `.env`, set `FLIGHT_PROVIDER=bts` and point `DATABASE_URL` at your database. Then:

```bash
ollama pull llama3.1:8b
uv run python -m delay_copilot.backtest.ingest_bts 2024-01
uv run alembic upgrade head
uv run uvicorn --factory delay_copilot.main:create_app --port 8000
```

```bash
curl -X POST localhost:8000/v1/diagnose \
  -H 'content-type: application/json' \
  -d '{"flight_no":"AA1143","date":"2024-01-12"}'
```

The response is `202 Accepted` with a `diagnosis_id`. With a local model, a diagnosis can take several minutes.

## API

| Endpoint | Purpose |
|---|---|
| `POST /v1/diagnose` | Start a diagnosis |
| `GET /v1/diagnose/{id}` | Status and result |
| `GET /v1/diagnose/{id}/stream` | Server-sent events, one per completed step |
| `GET /v1/backtest/report` | Evaluation metrics |
| `GET /v1/healthz` | Dependency health |
| `GET /docs` | Interactive documentation |

## Results

### Classifier backtest (US data)

The task: using only what was knowable before scheduled departure, name the cause of a flight that went on to arrive at least 15 minutes late. Ground truth comes from the cause-minute columns of the [BTS On-Time Performance](https://www.transtats.bts.gov/) data. Training uses four months of 2023; testing uses January and July 2024. Both samples are stratified with rare classes oversampled, so these figures do not reflect natural class frequencies.

Same 300 test flights, 50 per class:

| System | Macro-F1 | Accuracy |
|---|---|---|
| XGBoost | 0.400 | 0.407 |
| Hand-written rules | 0.212 | 0.297 |
| **LLM classifier (Llama 3.1 8B, local)** | **0.061** | **0.167** |
| Majority class | 0.048 | 0.167 |

Full test set of 4,200 flights (the LLM was not run on it):

| System | Macro-F1 | Accuracy |
|---|---|---|
| XGBoost | 0.446 | 0.459 |
| Hand-written rules | 0.198 | 0.287 |
| Majority class | 0.048 | 0.167 |

The LLM answered `LATE_AIRCRAFT` for 281 of the 300 flights. All its responses passed format validation. Median time per classification was about 46 seconds. Per-class metrics and confusion matrices are in [report.json](src/delay_copilot/backtest/report.json).

Reproduce (large downloads, several hours):

```bash
uv run python -m delay_copilot.backtest.ingest_bts 2023-01 2023-04 2023-07 2023-10 2024-01 2024-07
uv run python -m delay_copilot.backtest.ingest_iem_wx 2023-01 2023-04 2023-07 2023-10 2024-01 2024-07
uv run python -m delay_copilot.backtest.build_snapshots
uv run python -m delay_copilot.backtest.evaluate --agent-per-class 50
```

### Passenger-rights evaluation

Not available yet. BTS can validate only the **cause classifier**. The planned EU261, DGCA and US DOT paths will need a separate, hand-built set of test cases.

## Limitations

- The LLM classifier performs below the rules baseline, so its root-cause traces should not be relied on.
- Cause labels exist only for US domestic flights and depend on airline reporting.
- Citation checks confirm that a cited path exists, not that the reasoning is correct.
- Model confidence values are not calibrated.
- BTS records the aircraft that actually flew, which may not have been known before departure.
- Only one model has been evaluated, on 300 flights.
- The API has no authentication.

## Tech stack

Python 3.12, FastAPI, Pydantic, LangGraph, LiteLLM, instructor, PostgreSQL, SQLAlchemy, Alembic, DuckDB, Polars, XGBoost, scikit-learn, MLflow, pytest, ruff, mypy, GitHub Actions.

## Data sources

- US Bureau of Transportation Statistics, On-Time Performance
- Iowa Environmental Mesonet ASOS archive
- aviationweather.gov
- OurAirports

## Disclaimer

This project is for educational purposes. Nothing it produces is legal advice.
