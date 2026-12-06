# Delay Copilot: Complete Project Explanation

This guide is for every member of the team. Read it once from top to bottom, then use the question bank (section 17) and the cheat sheet (section 19) to revise.

**One rule for the evaluation: say exactly what works and what does not.** Section 3 lists both. Do not present a planned feature as finished.

---

## Contents

1. [The project in one minute](#1-the-project-in-one-minute)
2. [Background terms](#2-background-terms)
3. [Current status](#3-current-status)
4. [Architecture](#4-architecture)
5. [The pipeline, step by step](#5-the-pipeline-step-by-step)
6. [A real worked example](#6-a-real-worked-example)
7. [Design decisions and why](#7-design-decisions-and-why)
8. [The data](#8-the-data)
9. [The backtest](#9-the-backtest)
10. [Results and what they mean](#10-results-and-what-they-mean)
11. [API, database and reliability](#11-api-database-and-reliability)
12. [Technology stack](#12-technology-stack)
13. [Code map](#13-code-map)
14. [Testing and CI](#14-testing-and-ci)
15. [Problems we hit and how they were fixed](#15-problems-we-hit-and-how-they-were-fixed)
16. [Limitations and future work](#16-limitations-and-future-work)
17. [Question bank](#17-question-bank)
18. [How to run it](#18-how-to-run-it)
19. [Cheat sheet](#19-cheat-sheet)

---

## 1. The project in one minute

**Delay Copilot** is a backend system for flight passengers. The full goal is:

> Given a flight number and a date, find out **why** the flight was delayed, decide **what the passenger is owed** under the relevant law, and **draft the claim email**.

So far we have built the **first half**: collecting evidence about a flight, using a language model (LLM) to decide the cause of the delay, tracing it back through the aircraft's earlier flights, and **measuring how accurate that is** on real US flight data.

The main finding so far is a negative one: **our LLM classifier (a small local model) is less accurate than simple hand-written rules.** We found this because we built the measurement before building the rest.

**A 30-second version to say aloud:**

> "Airlines often tell passengers very little about why a flight is late. Our system gathers the flight record, the earlier flights of the same aircraft and the airport weather, freezes that evidence, and asks a language model to name the cause using only that evidence. If the cause is a late incoming aircraft, we trace back up to three flights to find where the delay started. We tested the classifier on US government delay data against three baselines. A small local model did not beat a simple rule-based method, and we report that honestly. The passenger-rights rules and claim drafting are built and checked on a separate hand-made test set."

---

## 2. Background terms

### Aviation

| Term | Meaning |
|---|---|
| **Flight number** | The service, e.g. AA1143 (AA = American Airlines). |
| **Tail number** | The registration of one physical aircraft, e.g. N903NN. This lets us follow the same plane across flights. |
| **Leg** | One take-off to one landing. |
| **Subject flight** | The flight we are asking about. |
| **Previous leg / inbound** | The flight the same aircraft made just before. |
| **ICAO / IATA code** | Airport codes. ICAO has four letters (KORD), IATA has three (ORD). Both mean Chicago O'Hare. |
| **METAR** | A coded airport weather observation, usually hourly. |
| **TAF** | A coded airport weather forecast. |
| **Ceiling** | Height of the lowest broken or overcast cloud layer. |
| **Flight category** | VFR (good), MVFR (marginal), IFR (poor), LIFR (very poor), based on visibility and ceiling. |
| **ATC / NAS** | Air Traffic Control / National Airspace System. |
| **BTS** | US Bureau of Transportation Statistics. It publishes every domestic flight by reporting airlines, with delay minutes split by cause. |

### Software and machine learning

| Term | Meaning |
|---|---|
| **LLM** | Large language model. We use Llama 3.1 8B, running locally. |
| **Ollama** | A tool that runs LLMs on your own computer. |
| **LangGraph** | A library for building a program as a graph of steps ("nodes") with shared state. |
| **Checkpoint** | A saved copy of progress after each step, so a crashed run can continue. |
| **Snapshot** | Our frozen bundle of evidence about one flight. |
| **Hash (SHA-256)** | A fingerprint of data. If any value changes, the fingerprint changes. |
| **API** | The set of web addresses other programs call. |
| **Backtest** | Testing a method on past data where the true answer is known. |
| **Baseline** | A simpler method used for comparison. |
| **Data leakage** | Accidentally letting the model see information it would not have had at prediction time, which makes results look better than they are. |
| **RAG** | Retrieval-Augmented Generation: first search documents, then give the found text to a model. Used for the regulation search (Phase 4). |

---

## 3. Current status

The project was planned in five phases.

| Phase | What it covers | Status |
|---|---|---|
| **1. Foundation** | Project setup, data contracts, data-collection tools, evidence snapshot | ✅ Built. Demonstrated on historical (BTS) data. |
| **2. Agent and API** | LangGraph pipeline, LLM classifier, propagation trace, web API, crash recovery | ✅ Built. Crash recovery demonstrated. Live flight data and tracing **not verified**. |
| **3. Backtest** | Historical data, leakage guard, three baselines, metrics | ✅ Built and run. ❌ **Target not met:** the LLM did not beat the rules baseline. |
| **4. Passenger rights** | Search over regulations, rules that compute what is owed | ✅ **Built.** 330 clauses, hybrid search, three rule engines, 100-case golden set. |
| **5. Claim and demo** | Claim email, demo web page, model comparison, README | ✅ **Built.** Claim endpoint, Streamlit dashboard, `/demo` page. Model comparison partly done (see README). |

The plan said that if the LLM lost to the rules baseline, we would stop and reconsider before building Phase 4. The 8B model did lose; we went on because the rights layer is deterministic and does not depend on the model's accuracy, and we say so openly. A retest on larger Groq models is in the README.

### Things that exist but have not been verified

- **Live flight data (AeroDataBox).** The code follows the provider's published API description, but we had no API key, so it has never received a real response. Its test data is hand-made.
- **Langfuse tracing.** The code is there; it has never been run against a Langfuse server.
- **Docker Compose and Dockerfile.** Written, never run (Docker was not installed).
- **Groq (cloud LLM).** Supported by configuration, never run.

### Things installed or defined but not yet used

- `pgvector` is enabled in the database, and `sentence-transformers` is installed, for the future search system.
- **Redis** is only checked by the health endpoint.
- The `Entitlement` data format exists, but nothing fills it in yet.
- The `static/` folder (demo page) and `tests/golden/` (rights test cases) are empty.

---

## 4. Architecture

```mermaid
flowchart TD
    U[Client] -->|POST /v1/diagnose| API[FastAPI]
    API -->|202 + diagnosis_id| U
    API --> G

    subgraph G[LangGraph pipeline, fixed order]
        A[1. resolve_flight] --> B[2. gather_evidence]
        B --> C[3. freeze_snapshot]
        C --> D[4. classify_cause]
        D --> E[5. trace_propagation]
    end

    A -.-> F[(Flight data: BTS replay or AeroDataBox)]
    B -.-> W[(Weather: IEM or aviationweather.gov)]
    D -.-> L[LLM via LiteLLM]
    E -.-> L
    G --> P[(PostgreSQL: results, checkpoints, cache)]
    U -->|GET status or live stream| API
    API --> P

    E --> H[6. resolve_jurisdiction] --> I[7. check_entitlement] --> J[8. draft_claim]
```

Steps 6 to 8 are built: jurisdiction (EU261 > DGCA > US DOT), entitlement by Python rules with the clause retrieved by search, and claim drafting where the model writes prose only.

**The key idea:** ordinary code decides *what to collect and in what order*. The LLM only does one narrow job: read the evidence and name the cause.

---

## 5. The pipeline, step by step

All pipeline code is in `src/delay_copilot/graph/`. Every step reads from a shared **state** and adds to it.

### Step 1: `resolve_flight`

**Input:** flight number and date.
**Does:** asks the flight provider for that flight.
**Output:** a `FlightLeg`: airports, tail number, scheduled and actual times, status and delay minutes.

There are two providers with the same interface, selected by the `FLIGHT_PROVIDER` setting:

| Provider | Source | Use |
|---|---|---|
| `bts` | Historical BTS files on disk, queried with DuckDB | Development, demo and backtest |
| `aerodatabox` | Commercial live API | Live flights (not yet verified) |

### Step 2: `gather_evidence`

1. **Follow the aircraft backwards.** Using the tail number, fetch that aircraft's flights on the same day and the day before. A flight is added to the chain only if:
   - it departed before the next one,
   - it was not cancelled,
   - it **landed at the airport where the next flight departs** (the chain must physically connect),
   - the gap between departures is at most 24 hours,
   - and we keep at most **3** previous legs.
2. **Get weather** for the departure airports of the whole chain, and for the arrival airport of the subject flight. For each, we take up to 3 observations from the 3 hours before the relevant time.
3. **Get the forecast (TAF)** only for recent flights, from the live weather service.

Which weather source?
- Flight within the last **14 days** → aviationweather.gov.
- Older → **Iowa Environmental Mesonet (IEM)** archive, because aviationweather.gov keeps only recent data.

Both sources give raw METAR text, and **one shared parser** (`tools/metar.py`) reads it. This matters: live and historical data produce identical features. The parser extracts visibility, wind, gusts, ceiling, flight category, and flags for thunderstorm, snow and freezing precipitation.

Every external call goes through one function (`tools/cache.py`) that:
- **caches** the response in PostgreSQL, so we do not ask twice,
- **retries** up to 4 times on server errors, network errors and "too many requests",
- respects the server's `retry-after` header.

### Step 3: `freeze_snapshot`

All the evidence is packed into one **`EvidenceSnapshot`**:

| Field | Content |
|---|---|
| `subject` | The flight in question |
| `prev_legs` | Up to 3 earlier legs, most recent first |
| `dep_wx` | Weather at departure airports of the chain |
| `arr_wx` | Weather at the subject's arrival airport |
| `dep_taf_raw` | Forecast, if available |
| `sources` | Where and when each piece was fetched |
| `snapshot_hash` | SHA-256 fingerprint of everything above |
| `snapshot_id` | An ID derived from the content |

To compute the hash, we write the data as **canonical JSON** (keys sorted, no extra spaces), so the same data always produces the same bytes. Identical evidence therefore gives an identical hash and ID.

**Why this matters:** we can prove which evidence led to a conclusion, and replay it exactly.

### Step 4: `classify_cause`

The LLM receives only the snapshot, written as lines of `path = value`:

```
$.subject.flight_no = AA1143
$.prev_legs[0].arr_delay_min = 180
$.dep_wx[0].visibility_sm = ...
```

(The hash, ID and source list are hidden from the model.)

It must return four things:

| Field | Meaning |
|---|---|
| `primary_cause` | One of the seven labels below |
| `confidence` | A number from 0 to 1 (self-reported by the model, **not calibrated**) |
| `reasoning` | Two to four sentences |
| `evidence_citations` | The exact paths that support the reasoning |

**The seven labels:**

| Label | Meaning |
|---|---|
| `LATE_AIRCRAFT` | The incoming aircraft was late, so this flight is knocked on |
| `CARRIER` | Airline's own responsibility: maintenance, crew, cleaning, baggage, fuelling |
| `WEATHER` | Significant weather: thunderstorm, snow, ice, very low visibility |
| `NAS` | Air traffic system: ATC, traffic volume, airport operations, low clouds slowing arrivals |
| `SECURITY` | Security breach, evacuation, screening problem |
| `MIXED` | Several causes, none clearly more than half |
| `UNKNOWN` | The evidence points nowhere |

**Controls on the model:**
- The output must match a strict format, checked by **Pydantic** through the **instructor** library.
- At least one citation is required, and **every cited path must really exist** in the snapshot.
- If a check fails, the error is sent back to the model and it retries.
- `temperature = 0` and a fixed seed (42), to make output as repeatable as possible.

**Important weakness:** we check that a cited path *exists*, not that it *supports* the sentence. See the worked example.

### Step 5: `trace_propagation`

"Late aircraft" is not really a root cause. It only says an *earlier* problem spread forward. So:

1. If the cause is `LATE_AIRCRAFT`, take the previous leg.
2. If that leg arrived less than **15 minutes** late, stop and note that the late-aircraft explanation is not supported.
3. Otherwise build a smaller snapshot with that leg as the subject, and classify it.
4. If the answer is again `LATE_AIRCRAFT`, go one leg further back.
5. Stop at a different cause, or after **3** hops.

The result is a `Diagnosis` containing:
- `primary_cause`: the cause of this flight's delay,
- `root_cause`: where the delay started,
- `propagation_chain`: readable list of the hops,
- plus confidence, reasoning, citations, the snapshot hash, the model used and the time taken.

This trace is the **main original idea** of the project: BTS data labels a flight "late aircraft" and stops there.

---

## 6. A real worked example

**Question:** why was American Airlines flight **AA1143** on **12 January 2024** delayed?

The real BTS data shows this chain, all flown by aircraft **N903NN** (times in UTC):

| Order | Flight | Route | Scheduled departure | Departure delay | Arrival delay |
|---|---|---|---|---|---|
| 3 legs before | AA1253 | Chicago → San Francisco | 11 Jan 19:40 | −2 min | −12 min |
| 2 legs before | AA2427 | San Francisco → Dallas | 12 Jan 01:27 | +16 min | −6 min |
| 1 leg before | AA2382 | Dallas → Chicago | 12 Jan 12:20 | +48 min | **+180 min** |
| **Subject** | **AA1143** | **Chicago → San Antonio** | 12 Jan 16:22 | **+295 min** | **+310 min** |

(Negative means early.)

**What the system produced:**
- Snapshot hash `a666c2ca…1810`, identical across two separate runs on the same machine.
- Primary cause: **LATE_AIRCRAFT** (the incoming flight arrived 180 minutes late).
- Root cause after tracing: **MIXED**.

**What went wrong, and we should admit it:** the model's written reasoning contained a factual error. It described the previous leg as "AA1143" delayed 48 minutes. In fact the previous leg was **AA2382**, which departed 48 minutes late and **arrived 180 minutes late**. The cited paths existed, so the check passed. This shows that **checking citations exist is not the same as checking the reasoning is correct**.

**One more observation:** the incoming aircraft arrived 180 minutes late, but AA1143 left 295 minutes late. The late aircraft cannot explain all of it by itself.

---

## 7. Design decisions and why

| Decision | Reason |
|---|---|
| **Fixed order of steps**, not a free "agent" that chooses tools | A free agent may collect different evidence each run, so results could not be reproduced or compared. |
| **The classifier uses only the frozen snapshot** | Runs can be replayed; every claim can be tied to evidence; repeat evaluations cost nothing. |
| **Rules compute money, not the LLM** | Compensation is a lookup by law. An LLM may invent figures. |
| **Treat late aircraft as propagation** | It is a symptom; the useful answer is where the delay began. |
| **`POST /diagnose` returns 202 immediately** | A diagnosis can take from seconds to minutes; a waiting request would time out. |
| **Historical weather from IEM** | aviationweather.gov cannot serve old dates. |
| **Leakage prevention enforced in code** | A promise to be careful is not enough; the program raises an error. |
| **Model chosen by configuration** | Switching from a local model to a cloud model needs only an environment variable. |
| **Keep SECURITY as a class** although rare | Our labels then match BTS categories directly. |
| **Measure before building further** | If the classifier is weak, we need to know early. We did, and it was. |

---

## 8. The data

### Flight data: BTS On-Time Performance

- 16 monthly files ingested: the sample months of **2023** (January, April, July, October) and **all 12 months of 2024**, **9,377,116** flights in total.
- Stored as **Parquet** (a compact column-based file format) and queried directly with **DuckDB**.
- Processing (`backtest/ingest_bts.py`):
  - keep only the needed columns,
  - convert airport codes to ICAO,
  - **convert local airport times to UTC** using each airport's time zone,
  - compute scheduled arrival as scheduled departure plus scheduled duration,
  - fail loudly if expected columns are missing.

### Weather data: IEM ASOS archive

- About **2.1 million** observations for the six months used in the backtest.
- Downloaded in batches of 60 stations, with pauses, because it is a free public service.
- Only routine and special reports are kept.

### Airport reference

`airports.csv` holds 3,971 airports (codes, coordinates, country, time zone), built from **OurAirports** (public domain) and IEM time-zone data.

### Regulation texts (for the next phase)

Stored in `rights/corpus/`:
- India: **DGCA** Civil Aviation Requirement, Section 3, Series M, Part IV, Revision 4,
- EU: **Regulation (EC) 261/2004**, and the court judgment **Sturgeon (C-402/07)**,
- US: **14 CFR Parts 250, 259 and 260**.

We have not obtained the 2026 revision of DGCA Part II (refunds).

> Raw data files are **not** on GitHub (they are large). Each machine downloads them with the commands in section 18.

---

## 9. The backtest

### The question

> If we had asked **before departure** why this flight would be late, how often would each method name the right cause?

### Where the "true answer" comes from

For delayed flights, BTS records minutes under five causes: carrier, weather, NAS, security, late aircraft.

**Our labelling rule:** take the cause with the most minutes. If it holds **more than half** of the total, that is the label. Otherwise the label is **MIXED**.

Example: carrier 20, NAS 15, late aircraft 10 → the largest is carrier with 20 of 45, which is under half → **MIXED**.

### Which flights

Only flights that arrived **at least 15 minutes late**, were not cancelled or diverted, and have a tail number and cause data.

| Split | Months | Rows | Per class |
|---|---|---|---|
| **Training** | Jan, Apr, Jul, Oct **2023** | 21,369 | 4,000 each, except SECURITY with 1,369 |
| **Test** | Jan, Jul **2024** | 4,200 | 700 each |

- Training and test come from **different years**, so the test data is genuinely unseen.
- Sampling is **stratified and balanced**: rare classes are deliberately over-represented. So these scores **do not reflect real-world frequencies**.
- Selection is by a fixed hash-based ordering, so the sample is reproducible.
- About **94%** of snapshots have at least one previous leg, and over **99%** have weather.

### Leakage prevention (`backtest/build_snapshots.py`)

The **cutoff** is the subject flight's scheduled departure.

1. The subject flight's outcome columns (delays, actual times, cancelled, diverted, all cause columns) are **forbidden**. Passing one raises `LeakageError`.
2. Previous legs are **masked**: anything that happened after the cutoff is removed. A plane still in the air has no arrival time.
3. Weather observed after the cutoff is excluded.
4. A final check, `assert_no_leakage`, runs when a snapshot is built **and again when it is loaded**.

Tests prove that a leaked field raises an error.

**A subtle caveat to admit:** BTS records the aircraft that *actually* flew. If the airline swapped aircraft shortly before departure, we use information that might not have been known earlier.

**An important difference:** in the backtest, the subject flight's own delay is hidden. In the API using historical data, the actual delay is present, because there we are explaining a delay that already happened. **The scores describe the pre-departure case.**

### The four methods compared

| Method | How it works |
|---|---|
| **Majority class** | Always answers the most common training label. The lowest bar. |
| **Hand-written rules** | If the inbound flight is 15+ minutes late (or overdue) → LATE_AIRCRAFT. Else if thunderstorm, snow, freezing precipitation or LIFR at departure or arrival → WEATHER. Else if IFR → NAS. Else → CARRIER. |
| **XGBoost** | A standard machine-learning model (boosted decision trees: 300 trees, depth 6, learning rate 0.05), trained on the 2023 data. |
| **Agent (LLM)** | Llama 3.1 8B with the prompt in `llm/prompts/classify.txt`. |

**XGBoost's inputs:** departure hour, month, weekday, scheduled duration, airline, both airports, number of previous legs, inbound delay, whether the inbound landed, turnaround time, turnaround minus inbound delay, and eight weather features for each of the departure and arrival airports.

The rules and the LLM prompt were written **before** looking at the labelled data. All methods read the same snapshots.

### The metrics

- **Accuracy:** share of correct answers.
- **Precision** (for a class): when the method says this class, how often is it right?
- **Recall:** of all true cases of this class, how many did it find?
- **F1:** a single score combining precision and recall (their harmonic mean).
- **Macro-F1:** the plain average of F1 over the six classes. Each class counts equally, so a method cannot score well by always guessing one class. **This is our main metric.**
- **Confusion matrix:** a table of true class against predicted class.

**Worked example:** "majority" always says LATE_AIRCRAFT on the balanced test set. Recall for that class is 1.0, precision 1/6 = 0.167, so F1 = 0.286. The other five classes score 0. Macro-F1 = 0.286 / 6 = **0.048**.

(Six classes are scored; `UNKNOWN` is never a true label, so predicting it counts as a miss.)

Runs are logged with **MLflow**, and LLM answers are **cached on disk**, so re-running the evaluation does not call the model again.

---

## 10. Results and what they mean

### Same 300 test flights (50 per class): the fair comparison

| Method | Macro-F1 | Accuracy |
|---|---|---|
| **XGBoost** | **0.400** | 0.407 |
| Hand-written rules | 0.212 | 0.297 |
| **LLM agent (Llama 3.1 8B)** | **0.061** | 0.167 |
| Majority class | 0.048 | 0.167 |

F1 per class:

| Method | CARRIER | WEATHER | NAS | LATE_AIRCRAFT | SECURITY | MIXED |
|---|---|---|---|---|---|---|
| Majority | .000 | .000 | .000 | .286 | .000 | .000 |
| Rules | .382 | .312 | .164 | .413 | .000 | .000 |
| XGBoost | .306 | .484 | .328 | .558 | .300 | .425 |
| Agent | .039 | .000 | .000 | .290 | .000 | .038 |

### All 4,200 test flights (without the LLM)

| Method | Macro-F1 | Accuracy |
|---|---|---|
| XGBoost | 0.446 | 0.459 |
| Rules | 0.198 | 0.287 |
| Majority | 0.048 | 0.167 |

The LLM was run on 300 flights only, because each answer took a long time on a local machine.

### LLM running figures

| Measure | Value |
|---|---|
| Invalid responses | 0 |
| Median time per classification | about 46 seconds |
| 95th percentile time | about 73 seconds |
| Average prompt size | about 3,744 tokens |
| Money cost | 0 (runs locally) |

### What the results mean

1. **The LLM answered LATE_AIRCRAFT for 281 of 300 flights** (also UNKNOWN 15, MIXED 3, CARRIER 1). It behaved almost like the majority baseline.
2. It was **not** a formatting failure: every answer was valid.
3. **A likely explanation, not yet tested:** almost every snapshot contains a previous leg, and the small model may jump to "late aircraft" whenever it sees one, without checking whether it was actually late. The prompt lists that label first, which may also matter. We should say these are hypotheses.
4. **XGBoost wins**, which was expected: it learned patterns from about 21,000 labelled examples, while the LLM got only written definitions.
5. **All methods are modest.** The best is under 0.5 macro-F1. Public flight and weather data simply do not reveal many causes; a maintenance or crew problem leaves little trace. SECURITY and MIXED are impossible for our rules, which never predict them.
6. **The propagation trace depends on this classifier**, so its root causes cannot currently be trusted.

### How to present a negative result confidently

> "We set the rule in advance that the model had to beat a simple baseline. We built the evaluation with a leakage guard, ran it, and the model failed. That tells us a small model with this prompt is not suitable. We would rather show that than a demo that only looks convincing."

### Possible next steps

1. Try a larger model on the same 300 flights.
2. Improve the prompt using **only the training data**, then test once. Tuning on test data would make the score dishonest.
3. Let XGBoost choose the cause, and use the LLM to explain it and write the claim.

---

## 11. API, database and reliability

### Endpoints

| Method and path | Purpose | Status |
|---|---|---|
| `POST /v1/diagnose` | Start a diagnosis; returns **202** and an ID | ✅ |
| `GET /v1/diagnose/{id}` | Status: pending, running, done or failed, plus result | ✅ |
| `GET /v1/diagnose/{id}/stream` | Live updates, one event per completed step (Server-Sent Events) | ✅ |
| `GET /v1/backtest/report` | The evaluation results | ✅ |
| `GET /v1/healthz` | Checks PostgreSQL and Redis | ✅ |
| `GET /metrics` | Request statistics for Prometheus | ✅ |
| `GET /docs` | Automatic interactive documentation | ✅ |
| `POST /v1/claims/draft` | Draft the claim email | ✅ |

Example request:

```json
POST /v1/diagnose
{"flight_no": "AA1143", "date": "2024-01-12"}
```

### Database (PostgreSQL)

| Table | Stores |
|---|---|
| `diagnoses` | Each request: status, step events, snapshot, result, error |
| `tool_cache` | Cached responses from external services |
| LangGraph checkpoint tables | Saved pipeline progress (created automatically) |

Table changes are managed with **Alembic** migrations.

### Crash recovery

After every step, LangGraph saves the state to PostgreSQL before continuing. When the server starts, it looks for unfinished diagnoses and **resumes** them from the last saved step.

**Demonstrated:** we force-killed the server while it was classifying. After restart, the log showed it resuming at `classify_cause`; the three earlier steps were not repeated.

### Other reliability features

- A **token-bucket rate limiter** controls how fast we call the Groq cloud service (30 requests per minute by default).
- Retries on rate limits and temporary failures.
- **Structured JSON logs** with the time taken by each step.
- If a step fails, the diagnosis is marked `failed` with the error message.

---

## 12. Technology stack

| Tool | Used for | Why |
|---|---|---|
| **Python 3.12 + uv** | Language and dependency management | Fast, reproducible installs with a lock file |
| **FastAPI + Uvicorn** | Web API | Asynchronous, automatic documentation |
| **Pydantic v2** | Data formats and validation | Rejects wrong data early |
| **LangGraph** | The pipeline | Explicit steps and checkpoints |
| **LiteLLM** | Talking to LLMs | One interface for many providers |
| **instructor** | Structured LLM output | Validates and retries automatically |
| **Ollama** | Local model | Free, works offline |
| **PostgreSQL + pgvector** | Storage; vector search later | One database for everything |
| **SQLAlchemy (async) + Alembic** | Database access and migrations | Standard tools |
| **Redis** | Intended cache service | Currently only health-checked |
| **DuckDB** | Querying flight files | Fast queries directly on Parquet |
| **Polars** | Data processing | Fast dataframe library |
| **XGBoost, scikit-learn** | Baseline model and metrics | Strong standard for table data |
| **MLflow** | Recording experiments | Keeps results comparable |
| **httpx + tenacity** | Web requests and retries | |
| **structlog, Prometheus, Langfuse** | Logs, metrics, LLM tracing | |
| **pytest + respx** | Testing without network access | |
| **ruff, mypy** | Style and type checking | |
| **Docker Compose** | Running all services together | Written, not yet run |
| **GitHub Actions** | Automatic checks on each push | |

---

## 13. Code map

```
src/delay_copilot/
├── main.py                 Creates the web application and connects everything
├── config.py               All settings, read from the .env file
├── airports.py, .csv       Airport reference data
├── schemas/                Data formats
│   ├── evidence.py           FlightLeg, WxObs, EvidenceSnapshot, hashing
│   ├── diagnosis.py          CauseLabel, Diagnosis
│   └── entitlement.py        ClauseRef, Entitlement (for the next phase)
├── tools/                  Data collection
│   ├── flight_status.py      Live provider (AeroDataBox)
│   ├── bts_replay.py         Historical provider
│   ├── prev_leg.py           Follows the aircraft backwards
│   ├── airport_wx.py         Weather
│   ├── metar.py              Weather report parser
│   └── cache.py              Caching and retries
├── graph/                  The pipeline
│   ├── build.py              Connects the steps in order
│   ├── state.py              Shared data between steps
│   ├── runner.py             Runs and resumes a diagnosis
│   ├── snapshot_cli.py       Prints a snapshot twice to compare hashes
│   └── nodes/                One file per step
├── llm/                    Model access, rate limiter, prompt
├── api/                    Web endpoints
├── db/                     Database tables and access
├── backtest/               Data ingest, snapshots, baselines, evaluation, report.json
└── rights/                 Regulation texts; rules to be written
migrations/                 Database table definitions
tests/                      Automated tests and recorded responses
```

---

## 14. Testing and CI

**33 tests**, all passing, and none use the network.

| Area | What is checked |
|---|---|
| Tools | Flight lookup and previous leg; unexpected responses raise errors; chain airports must connect; both weather sources; METAR parser; retry timing; rate limiter |
| Pipeline | Hash stays stable and changes with content; fake or empty citations rejected; tracing finds a root cause and stops when the inbound was on time; resume does not repeat finished steps |
| API | 202 response, then status checking and live stream |
| Backtest | Leaked fields raise errors; nothing after the cutoff survives; altered snapshots rejected; labelling rule; rules baseline; time-zone conversion |
| Database | Hosted connection addresses work |

- Weather test recordings are **real** responses. AeroDataBox test data is **synthetic**, built from its documentation.
- Tests replace the LLM with a fake, so they check **our code**, not model quality. Model quality is measured by the backtest.
- **GitHub Actions** runs style checks, formatting check, type check and tests on every push. The first run passed.

---

## 15. Problems we hit and how they were fixed

| Problem | Fix |
|---|---|
| The hash was stable within one program run but changed between runs | Cache external responses in PostgreSQL, so fetch times stay the same |
| Weather from the archive included extra 5-minute readings, differing from the backtest data | Request only routine and special reports |
| An airport code changed (PBI renamed to DJT), so historical flights stopped matching | Added a table of old codes |
| BTS times are in local airport time | Convert to UTC using each airport's time zone |
| Hosted database addresses failed with the async driver | Translate the connection settings automatically |

---

## 16. Limitations and future work

### Limitations

1. The LLM classifier performs below the rules baseline.
2. Only **US domestic** data can validate the classifier. BTS says nothing about Indian or EU flights.
3. The test set is balanced, so scores differ from real-world performance.
4. Only 300 flights were used to test the LLM, and only one model.
5. Citation checks confirm paths exist, not that the reasoning is true.
6. Model confidence is not calibrated.
7. Public data lacks key information such as maintenance, crew and ATC instructions.
8. Backtest labels rely on airlines' own reporting of causes to BTS.
9. The aircraft tail number is the one that actually flew.
10. Live data, tracing and Docker are unverified.
11. The rights and claim features do not exist yet.
12. No user login or access control on the API.

### Planned next (Phase 4 and 5)

- Split regulations into **individual clauses**.
- **Hybrid search**: keyword search plus meaning-based (vector) search, merged with Reciprocal Rank Fusion, then re-ranked by a second model. Keyword search matters because laws contain exact terms such as "Article 7".
- Decide which law applies, using fixed rules.
- **Python rules** compute the entitlement:
  - **EU261:** cash depending on distance (EUR 250, 400 or 600), generally not owed for extraordinary circumstances.
  - **India (DGCA):** for delays, meals, rebooking, refund or hotel depending on the situation, but no fixed cash for delay alone; cash applies to cancellation and denied boarding.
  - **US:** refund rights for cancellation or significant change, with no general delay compensation.
- Test those rules against 60 to 100 hand-checked cases.
- Draft the claim email with a "This is not legal advice" notice, build a demo page, and compare three models.

---

## 17. Question bank

### General

**Q1. What problem does your project solve?**
Passengers often do not know why a flight is delayed or what they are owed. We aim to diagnose the cause from evidence and then apply the law. The diagnosis part is built; the law part is next.

**Q2. What is new here?**
Tracing a "late aircraft" delay back through the same aircraft's earlier flights to find where it began, with evidence that is frozen and traceable. The trace is built, but its accuracy depends on the classifier, which is not yet good enough.

**Q3. Is it finished?**
No. Phases 1 to 3 are built. Passenger rights, claim drafting and the demo page are not.

**Q4. What does the user give and get?**
Gives a flight number and date. Gets a cause, root cause, chain of flights, explanation and citations.

### Design

**Q5. Why not let the AI decide which tools to use?**
Runs would not be repeatable, so evaluation would be meaningless. Our code fixes the steps; the model only classifies.

**Q6. Why freeze and hash the evidence?**
For reproducibility and traceability. The same evidence gives the same fingerprint.

**Q7. Is it really an "agent"?**
It is an agentic pipeline with a fixed state machine, not a free-roaming agent. That was a deliberate choice.

**Q8. Why return 202 instead of the answer?**
202 means "accepted, still processing". With a local model one classification takes about 46 seconds, and tracing adds more.

**Q9. What happens if the server crashes?**
It resumes from the last checkpoint stored in PostgreSQL. We demonstrated this by killing the process during classification.

**Q10. Can you change the model?**
Yes, by changing one environment variable, because all calls go through LiteLLM.

### AI and evaluation

**Q11. How do you stop the model from inventing things?**
It sees only the snapshot, must return a strict format, and must cite paths that exist, otherwise it retries. This reduces but does not eliminate errors, as our AA1143 example shows.

**Q12. Did you train the LLM?**
No. We used a pretrained model with a written prompt. Only XGBoost was trained.

**Q13. Why is your model worse than simple rules?**
It predicted "late aircraft" for 281 of 300 flights. We suspect the small model over-reacts to the presence of a previous leg, but we have not proven it.

**Q14. Then why use an LLM at all?**
It can produce readable explanations with citations and will write claim emails. For choosing the label, our evidence currently favours XGBoost, and combining the two is a sensible next step.

**Q15. Why macro-F1 and not accuracy?**
It treats every class equally and exposes a model that always guesses one class.

**Q16. What is data leakage and how did you prevent it?**
Giving the model information from after the prediction time. We forbid outcome columns, hide later events and check every snapshot in code.

**Q17. Why train on 2023 and test on 2024?**
So the test data is unseen and later in time, as in real use.

**Q18. Why balance the classes?**
Rare causes such as security would otherwise barely appear. The cost is that scores do not represent natural frequencies.

**Q19. Why not test the LLM on all 4,200?**
At about 46 seconds each that would take roughly two days. We compared all methods on the same 300.

**Q20. Is 0.40 good for XGBoost?**
It is far above the 0.048 majority baseline but still modest. Public data does not capture many causes.

**Q21. How is the true cause decided?**
From BTS delay minutes: the biggest category if above half, otherwise MIXED.

**Q22. Did you tune anything on the test set?**
No. The rules and prompt were written before looking at labelled data, and the results are reported as they came out.

### Technical

**Q23. Why PostgreSQL?**
One database holds results, cache and checkpoints, and with pgvector it can also do vector search later.

**Q24. Why DuckDB?**
It queries millions of rows in Parquet files directly, without loading them into a database server.

**Q25. How do you test without internet?**
Recorded and synthetic responses replayed with respx, plus a fake LLM.

**Q26. What if an external API is down or rate-limits you?**
We retry with waiting, respect `retry-after`, and cache responses. If it still fails, the diagnosis is marked failed.

**Q27. What if the API returns an unexpected format?**
The program raises an error. It does not guess.

**Q28. How are secrets handled?**
Keys live in a local `.env` file that is not uploaded. `.env.example` lists the variable names without real keys.

### Rights and law

**Q29. Can your system tell me how much money I get?**
Yes, for the rights layer: the 100-case golden set (a separate evaluation from BTS). Its limit is that the same people wrote the rules and the cases.

**Q30. Why will you not let the LLM compute the amount?**
Legal amounts must be exact. Rules written in code are testable; model output is not guaranteed.

**Q31. Does weather affect compensation?**
Under EU261, extraordinary circumstances such as severe weather can remove the right to cash, although duties of care may still apply. That is why finding the true cause matters.

---

## 18. How to run it

Code: https://github.com/Sahojit/capstone-project

### Checks that need only Python and uv

```bash
git clone https://github.com/Sahojit/capstone-project.git
cd capstone-project
uv sync
uv run pytest -q
uv run ruff check .
uv run mypy
```

**This is the safest thing to show live.** Continuous integration runs the same checks.

### Running the full system

You need: PostgreSQL with the pgvector extension, Ollama with `llama3.1:8b`, and the downloaded data. Redis is optional (without it the health check reports "degraded").

```bash
cp .env.example .env        # then edit: FLIGHT_PROVIDER=bts and DATABASE_URL
ollama pull llama3.1:8b

uv run python -m delay_copilot.backtest.ingest_bts 2024-01
uv run alembic upgrade head
uv run uvicorn --factory delay_copilot.main:create_app --port 8000
```

Then open `http://localhost:8000/docs`, or:

```bash
curl -X POST localhost:8000/v1/diagnose \
  -H 'content-type: application/json' \
  -d '{"flight_no":"AA1143","date":"2024-01-12"}'

curl localhost:8000/v1/diagnose/<diagnosis_id>
```

The first weather lookup needs internet access. The snapshot hash may differ from ours on another machine, because it includes when the data was obtained.

### Re-running the backtest (large downloads, many hours)

```bash
uv run python -m delay_copilot.backtest.ingest_bts 2023-01 2023-04 2023-07 2023-10 2024-01 2024-07
uv run python -m delay_copilot.backtest.ingest_iem_wx 2023-01 2023-04 2023-07 2023-10 2024-01 2024-07
uv run python -m delay_copilot.backtest.build_snapshots
uv run python -m delay_copilot.backtest.evaluate --agent-per-class 50
```

The last command overwrites `backtest/report.json`.

### Before the evaluation

- Rehearse the demo on the machine you will use. Do not rely on the Docker setup; it has never been run.
- A diagnosis with a local model can take **several minutes**. Run one beforehand and keep the result.
- Keep `backtest/report.json` open to show the results.

---

## 19. Cheat sheet

| Fact | Value |
|---|---|
| Project | Delay Copilot |
| Pipeline | resolve → gather → freeze → classify → trace |
| Cause labels | 7 (6 scored in the backtest) |
| Previous legs traced | up to 3 |
| "Delayed" threshold | 15 minutes |
| Model | Llama 3.1 8B, local, temperature 0, seed 42 |
| BTS flights ingested | about 9.4 million, 16 months |
| Training rows (2023) | 21,369 |
| Test rows (2024) | 4,200 |
| LLM test rows | 300 |
| Macro-F1 on the same 300 | XGBoost 0.400, Rules 0.212, **LLM 0.061**, Majority 0.048 |
| LLM said "late aircraft" | 281 of 300 |
| Median LLM time | about 46 s |
| Automated tests | 33, no network needed |
| Done | Phases 1–3 |
| Not done | Rights rules, claim email, demo page |

### Suggested split for presenting

| Speaker | Topic | Sections |
|---|---|---|
| A | Problem, status, architecture, design decisions | 1, 3, 4, 7 |
| B | Data collection, snapshot, classifier, tracing, example | 5, 6, 8 |
| C | Backtest, leakage, metrics, results | 9, 10 |
| D | API, database, testing, limitations, future work, demo | 11, 14, 16, 18 |

**Everyone should still be able to answer:** what the project does, what is finished, what the main result is, and what comes next.

If you do not know an answer, say so and explain how you would find out. Do not guess numbers.


## Addendum: Phases 4 and 5 (what was built)

- **Chunking:** clause level, 330 chunks (EU261 83, Sturgeon 73, DGCA 47, US 14 CFR 260: 44, 250: 42, 259: 41). Keys look like `eu261:Article 7(1)`.
- **Search:** Postgres full-text (`ts_rank_cd`, **not** true BM25) plus pgvector (bge-small), fused with reciprocal rank fusion (k=60), then reranked by a cross-encoder (bge-reranker-base). Ablation in `rights/retrieval_report.json`.
- **Rule engines:** `rights/rules/eu261.py`, `dgca.py`, `us_dot.py`. They return an `Entitlement` with the cited clauses. The EU amendment applying from 23 Oct 2027 makes the engine refuse later dates.
- **Claim validator:** rejects any money amount other than the computed one, requires the decisive clause, forbids clause numbers not in the cited set.
- **Not implemented:** US denied-boarding compensation (Part 250). The engine returns an explicit blocking reason.
- **Assumptions** (state these if asked): DGCA night window 2000-0300 inclusive; DGCA cancellation cash only when told under 24 h before departure or never; extraordinary is inferred from the diagnosed cause (weather, ATC, security), and an unresolved cause counts as not extraordinary; missing DGCA fare means no amount is invented.
- **Dashboard:** `uv run streamlit run src/delay_copilot/dashboard.py`. Streamlit was added at the team's request and is outside the original spec.
