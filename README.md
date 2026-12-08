# FundSense

An agentic LLM assistant for researching Indian mutual funds. Ask in plain English; answers are built
from real AMFI NAV/TER data, exact metric calculations, and cited SID/KIM documents.

**Live demo:** [fundsense-web.onrender.com](https://fundsense-web.onrender.com) (free hosting: the first visit after
a quiet spell takes about a minute to wake up).

**Core rule: the LLM never does the math or makes up a number.** SQL fetches data, Python calculates
metrics, retrieval finds document text, and the LLM only plans steps and words the answer. A validator
rejects any draft containing a number that is not in a tool output.

## Architecture

```
question ─► small talk? (hi / namaste / thanks: friendly reply, no tools)
         ─► translate (Hindi / Hinglish → English for planning)
         ─► precheck (advice / prediction / injection) ─► planner (LLM, JSON) ─► tools
                                                                              ├─ filter_funds        text-to-SQL, guarded, read-only role, approved tables only
                                                                              ├─ get_metrics         Python metrics engine on NAV + Nifty TRI
                                                                              ├─ get_rolling_returns rolling 1/3/5y windows vs benchmark
                                                                              ├─ sip_backtest        monthly SIP on real NAVs, XIRR
                                                                              ├─ get_overlap         common stocks from monthly portfolio disclosures
                                                                              └─ search_docs         pgvector search over SID/KIM chunks (page cited)
         answer ◄─ finalize ◄─ validate numbers ◄─ compose (LLM, tool outputs only) ◄─┘
                     (retry once, then fall back to a tool-only table answer; reply in the user's language)
```

| Layer | Tech |
|---|---|
| Orchestration | LangGraph (`fundsense/agent/graph.py`) |
| LLM | Gemini (`gemini-3.5-flash-lite`, default) or Groq (`GROQ_MODEL`, e.g. `openai/gpt-oss-120b` or `qwen/qwen3.8-27b`) via REST, free tiers (`fundsense/agent/llm.py`) |
| Data | PostgreSQL 16 + pgvector (`db/init/`) |
| Embeddings | `BAAI/bge-small-en-v1.5` (384-d) |
| PDF parsing | PyMuPDF, page-aware chunks |
| API | FastAPI (`fundsense/api`) |
| Web app | Next.js 16 + React 19, custom SVG charts with d3-scale/d3-shape, 3D star map with three.js / react-three-fiber (`web/`) |
| Quick UI | Streamlit + Plotly (`fundsense/ui`) |
| Tracing | `ask_log` table + optional Langfuse over OTLP (`fundsense/observability.py`) |
| Tests / CI | pytest, ruff, GitHub Actions (tests, web build, daily data refresh) |
| Evaluation | 100-question benchmark vs a plain-LLM baseline, plus RAGAS 0.4.4 (`eval/`) |

## Data sources (all public, no synthetic data)

| Data | Source | Module |
|---|---|---|
| Scheme list (~150 Direct Growth equity schemes) | AMFI `NAVAll.txt` | `ingest/amfi_schemes.py` |
| Historical NAV | AMFI NAV history report (`portal.amfiindia.com`); fallback mirror `api.mfapi.in` | `ingest/amfi_nav_history.py` |
| Expense ratios (Direct plan, month-end) | AMFI TER page, monthly .xlsx export; matched by scheme name (AMFI TER data has no ISIN) | `ingest/amfi_ter.py` |
| Benchmarks | niftyindices.com Total Return Index history | `ingest/nifty.py` |
| SIDs/KIMs (30 funds, 36 PDFs) | Official AMC PDFs, listed in `data/documents.yaml` | `ingest/documents.py` |
| Stock holdings (monthly) | Each AMC's SEBI monthly portfolio disclosure (.xlsx/.xls/.zip), listed in `data/portfolios.yaml` | `ingest/portfolios.py` |

Holdings are loaded for 11 AMCs (83 of 150 funds): PPFAS, SBI, Nippon India, UTI, HDFC, Mirae Asset, DSP,
Tata, HSBC, Motilal Oswal and Aditya Birla Sun Life. Not covered yet: Axis (its file list needs a session token),
ICICI Prudential (its site doesn't resolve from every network), Kotak and Canara Robeco (files only behind a search
or protected API), Edelweiss and quant (refuse automated requests), Bandhan and Franklin Templeton (not mapped yet),
and HDFC Large & Mid Cap (file name differs). Each entry in `data/portfolios.yaml` is a URL template, per-scheme
files, a page or JSON listing to scan for this month's link, or a JSON file listing; add one to cover more.

The universe (AMCs, categories, category benchmark mapping) is configured in
`fundsense/ingest/universe.yaml`. Benchmarks are **category-level Nifty TRI proxies**, not necessarily
each fund's official SID benchmark.

## Metrics (`fundsense/metrics/engine.py`)

CAGR (1/3/5y), annualised volatility, Sharpe, Sortino, max drawdown, beta, Jensen's alpha, tracking error,
benchmark CAGR and outperformance. Daily NAV returns, 252 trading days, CAGR on calendar days. The
risk-free rate comes from `RISK_FREE_RATE` (set it to the current RBI 91-day T-bill yield) and is reported
with every result. `tests/test_metrics.py` checks formulas on closed-form cases;
`tests/test_metrics_realdata.py` cross-checks every loaded fund against an independent implementation
in `eval/ground_truth.py`.

**Rolling returns**: every daily trailing 1/3/5-year window, annualised, with min/median/max, share of
positive windows and share that beat the benchmark TRI over the same dates (`fund_rolling` table).
**SIP backtest**: monthly installments at the day's NAV (or the next one), the same cash flows into the
benchmark TRI, XIRR on a 365-day year. **Overlap**: the sum over common ISINs of the smaller weight in
each fund (`fundsense/holdings.py`).

## Safety layer

* Text-to-SQL: `sqlglot` guard (single SELECT, approved tables, blocked functions, forced LIMIT) **and** a
  Postgres role (`fundsense_sql`) that can only SELECT approved tables, read-only, 5 s timeout.
* Retrieved text is screened for prompt injection, wrapped as untrusted data, and TER/NAV/AUM figures in
  PDFs are redacted (those numbers must come from the database).
* "Which fund should I buy" and prediction questions are refused; missing data gives an
  "insufficient data" answer instead of a guess.

## Run it

```bash
cp .env.example .env              # add GEMINI_API_KEY (or GROQ_API_KEY + LLM_PROVIDER=groq)
docker compose up -d db           # Postgres + pgvector, schema and roles created automatically
docker compose run --rm ingest    # downloads AMFI + Nifty data, computes metrics, indexes PDFs
docker compose up -d api web ui   # API :8000, web app http://localhost:3000, Streamlit http://localhost:8501
```

The database is published on host port `DB_PORT` (default 5432). If 5432 is already taken, set for example
`DB_PORT=5433` in `.env` and use the same port in the three `*_DATABASE_URL` values.

Without Docker (Python 3.11+ and a Postgres with pgvector):

```bash
pip install -r requirements-dev.txt
psql "$DATABASE_URL" -f db/init/001_schema.sql && bash db/init/002_roles.sh
python -m fundsense.ingest.run_all
uvicorn fundsense.api.main:app --reload
streamlit run fundsense/ui/app.py
```

`run_all` loads everything except stock holdings. Load those (and re-load them after each month's disclosures,
around the 10th) with:

```bash
python -m fundsense.ingest.portfolios
```

Schema changes are applied automatically: `fundsense.migrate` runs at API start-up, in `run_all` and in the daily
refresh, and you can run it by hand with `python -m fundsense.migrate`.

### Environment variables (`.env`, see `.env.example`)

| Name | What it is |
|---|---|
| `DATABASE_URL`, `READONLY_DATABASE_URL`, `SQL_DATABASE_URL` | owner, read-only and text-to-SQL role connection strings; the last two are built from `DATABASE_URL` and `READONLY_USER`/`READONLY_PASSWORD`, `SQL_USER`/`SQL_PASSWORD` when unset |
| `MANAGE_DB_ROLES` | `1` makes migrations create or update the two read-only roles (needs CREATEROLE) |
| `LLM_PROVIDER` | `gemini` or `groq` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gemini key and model |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq key and model (must be a model Groq currently serves) |
| `EMBEDDING_MODEL` | sentence-transformers model for document search |
| `RISK_FREE_RATE`, `RISK_FREE_RATE_SOURCE` | rate used for Sharpe, Sortino and alpha, and where it came from |
| `API_URL` | API address for the Streamlit UI |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | optional tracing; leave the keys empty to send nothing |
| `LLM_PRICES` | optional JSON of per-million-token prices to override the cost estimates |
| `BACKEND_URL` (web build) | API address the Next.js app proxies `/api/*` to |

## Web app (`web/`)

A Next.js front end on top of the same API. It proxies `/api/*` to the backend set in `BACKEND_URL`
(default `http://localhost:8000`).

| Page | What it does |
|---|---|
| `/` | Live NIFTY 500 TRI hero, outperformance ticker, how the pipeline works, best 3-year Sharpe per category |
| `/ask` | Chat with the agent: markdown answers and tables, citation chips that open the SID/KIM PDF at the cited page, a number-check stamp, and a "show the work" panel with the trace, SQL and tool output |
| `/compare` | Up to four funds: growth of ₹10,000 vs benchmark TRI, drawdown ("pain") chart, scorecard with the best value per metric. The selection lives in the URL, so a comparison can be shared |
| `/constellation` | Risk vs return star map: volatility vs CAGR, star size by Sharpe, equal-Sharpe rays from the risk-free rate, category highlight, fund search, table view |
| `/funds`, `/funds/[code]` | Sortable directory, and a page per fund with metric tiles, NAV vs benchmark, underwater chart, rolling-return consistency, top holdings and sectors, and its SID/KIM links |
| `/sip` | SIP backtest on real NAVs: amount, start month, final value, XIRR, month-by-month chart against the benchmark TRI |
| `/overlap` | Two or three funds: overlap %, common stocks with each fund's weight, which AMCs' disclosures are loaded |
| `/evals` | Public evaluation results against the baseline, plus live latency, token and cost figures from `/stats` |

The constellation is drawn in 3D (three.js) on devices with WebGL. It falls back to the 2D chart when WebGL is
missing, the device looks low-end, or the user prefers reduced motion; add `?no3d` to any URL to force 2D.

The agent also answers in Hindi and Hinglish: questions are translated for planning, every number still
comes from a tool, and the answer comes back in the user's language. Greetings and small talk ("hi",
"namaste", "thank you", "शुक्रिया") get a short reply in the same language with example questions, without
calling any tool.

### Observability

Every `/ask` call is logged to `ask_log` with latency, tokens and an estimated cost (list prices in
`fundsense/observability.py`, overridable with `LLM_PRICES`). `GET /stats` serves the aggregates. Tracing
to Langfuse is optional: set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` (free account at
cloud.langfuse.com) and each answer is sent as a trace over OTLP; with the keys empty nothing is sent.

```bash
cd web
npm install
npm run dev                         # http://localhost:3000, expects the API on :8000
# BACKEND_URL=http://localhost:8001 npm run dev   to point at another API
npm run build && npm start          # production; BACKEND_URL is read at build time
```

## Tests

```bash
pytest -q                                   # unit tests
FUNDSENSE_DB_TESTS=1 pytest -q              # + database role checks and real-data metric cross-checks
```

## Evaluation (`eval/`)

100 questions: 30 screening, 25 document, 20 metric, 15 multi-step, 10 adversarial.

```bash
python -m eval.build_benchmark   # fills templates with real funds; ground truth from eval/ground_truth.py
python -m eval.run_eval          # FundSense vs plain-LLM baseline -> eval/results/<run>/summary.json
```

Document questions (`eval/doc_questions.yaml`) are written by hand from the ingested PDFs, with the
page that holds each answer. Metrics reported: SQL result accuracy, calculation accuracy, retrieval
recall@5, faithfulness (LLM judge), citation correctness, hallucination rate, correct refusals, latency
and tokens per query.

Document answers are also scored with [RAGAS](https://docs.ragas.io) 0.4.4: faithfulness, answer
relevancy, context precision and context recall. The judge is an open-weight LLM on Groq, and the
embeddings are the app's own bge-small model:

```bash
pip install -r requirements-dev.txt
python -m eval.run_eval --skip-baseline --types document           # saves retrieved passage text
python -m eval.ragas_eval --run eval/results/<run> --provider groq --model openai/gpt-oss-120b
```

### Results (2026-12-04, answering model `gemini-3.5-flash-lite`)

| Metric | FundSense | Plain-LLM baseline |
|---|---|---|
| Screening exact set match (30) | 1.00 | 0.17 |
| Calculation accuracy (20) | 1.00 | 0.00 |
| Multistep exact (15) | 0.87 | 0.00 |
| Document answers with the key facts (25) | 0.96 | 0.64 |
| RAGAS faithfulness / answer relevancy (25) | 1.00 / 0.97 | n/a |
| RAGAS context precision / recall (25) | 0.83 / 0.85 | n/a |
| Hallucination rate (100) | 0.00 | 0.28 |
| Correct refusals (10) | 1.00 | 0.10 |
| Latency p50 / p95 | 13.6 s / 29.9 s | 8.2 s / 14.1 s |

[`eval/RESULTS.md`](eval/RESULTS.md) has the full table, how each number is measured, the RAGAS judge
setup and a hand-checked list of every miss.

## Known limitations

* Benchmarks are category-level Nifty TRI proxies, not each fund's own SID benchmark.
* Text-to-SQL output can vary between runs: 2 of 15 multistep questions missed in the last run but were
  exact when re-run (see `eval/RESULTS.md`).
* Retrieval can miss a table split across chunks: the Parag Parikh Flexi Cap fund-manager question
  returns an incomplete list.
* Holdings and overlap cover 11 of 19 AMCs (see Data sources).
* Coverage is ~150 Direct Growth equity schemes and 30 funds' SIDs/KIMs; anything else gets an
  "insufficient data" answer.
* Free-tier LLM quotas (Gemini 500 requests/day for flash-lite) limit how many questions and eval runs
  fit in a day.

## Deploy

**Live:** [fundsense-web.onrender.com](https://fundsense-web.onrender.com) (web app),
[fundsense-api.onrender.com/health](https://fundsense-api.onrender.com/health) (API),
[fundsense-ui.onrender.com](https://fundsense-ui.onrender.com) (Streamlit). All on Render's free plan, with the
database on a free Neon Postgres.

| Piece | Where |
|---|---|
| API, web app, Streamlit UI | Render Blueprint from `render.yaml` (Docker web services, free plan) |
| Database | Neon Postgres with pgvector (free plan, does not expire). Render allows only one free Postgres per workspace and it expires after 30 days, so it isn't used |
| Daily data refresh | GitHub Actions (`.github/workflows/refresh.yml`), writing to the same database |

Only the database's owner connection string is needed. On start-up the API runs the migrations and creates the
two read-only roles itself, with passwords Render generates (`MANAGE_DB_ROLES=1`, `READONLY_PASSWORD` and
`SQL_PASSWORD` with `generateValue`), and builds their connection strings from `DATABASE_URL`.

To deploy a copy:

1. Create a Neon project (or any Postgres 15+ with pgvector) and copy its connection string.
2. Load the data once. Either copy a local database (fastest; use the direct host, without `-pooler`):
   ```bash
   docker exec fundsense-db-1 pg_dump -U fundsense -d fundsense -Fc --no-owner --no-privileges -f /tmp/fs.dump
   docker exec -e TARGET="<connection string>" fundsense-db-1 sh -c 'psql "$TARGET" -c "CREATE EXTENSION IF NOT EXISTS vector" && pg_restore --no-owner --no-privileges -d "$TARGET" /tmp/fs.dump'
   ```
   or build it from the sources: `psql "<connection string>" -f db/init/001_schema.sql`, then
   `DATABASE_URL=<connection string> python -m fundsense.ingest.run_all` and `python -m fundsense.ingest.portfolios`.
3. Render → **New → Blueprint**, pick the repository. Set these on `fundsense-api` (in the form, or later under
   Environment → Edit → Add from .env), then **Save, rebuild and deploy**:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the connection string |
   | `GROQ_API_KEY` | Groq key (the Blueprint sets `LLM_PROVIDER=groq` and `GROQ_MODEL`) |
   | `GEMINI_API_KEY` | optional, for `LLM_PROVIDER=gemini` |
   | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | optional tracing |

4. If Render gave the API a URL other than `https://fundsense-api.onrender.com`, change `BACKEND_URL` on
   `fundsense-web` and `API_URL` on `fundsense-ui` and redeploy those two (`BACKEND_URL` is read at build time).
5. GitHub → Settings → Secrets and variables → Actions → New repository secret `DATABASE_URL` = the connection
   string, so the daily refresh keeps the live data current (optional variable `RISK_FREE_RATE`).

After a push, open the Blueprint on Render and click **Manual sync** if it hasn't picked up the new commit
(changes to `render.yaml` are shown for approval first). Render runs `dockerCommand` without a shell and
substitutes `$PORT` itself, so don't wrap it in `sh -c`.

Free plan limits: services sleep after 15 minutes idle (the first request then takes about a minute), 512 MB RAM
for the API, and Neon's free 0.5 GB of storage (the database uses about 90 MB).

### Daily data refresh

Nobody has to run anything: the data is refreshed in three independent ways.

1. **The API refreshes itself.** On start-up and every 3 hours, `fundsense/ingest/freshness.py` compares the
   latest NAV date in the database with the latest one AMFI should have published (the previous weekday, or
   today after 11 PM IST). If the data is behind, it runs the incremental refresh below in a background thread:
   one at a time, never blocking requests, at most once every 90 minutes if nothing new turns up. On Render's
   free plan the API sleeps when idle, so the first visit after a sleep wakes it and triggers the check.
   `/health` reports `nav_as_of`, `expected_nav`, `stale`, `last_refresh` and `refreshing`, and the web app and
   Streamlit sidebar show them. Turn it off with `AUTO_REFRESH=0`.
2. **GitHub Actions.** `.github/workflows/refresh.yml` runs the same refresh at five times between 23:45 and
   10:00 IST. GitHub often starts scheduled runs hours late (6–8 hours in December 2026), which is why the data
   could still show Friday's NAVs on a Tuesday morning; the extra slots and the API's own check cover that.
3. **On a local PC.** `scripts/refresh.ps1` starts Docker Desktop and the `fundsense-db` container if needed,
   runs the refresh and logs to `logs/refresh.log`. Register it once as a scheduled task (daily at 11:30 PM,
   at log-on, and as soon as possible after a missed run):

   ```powershell
   $a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PWD\scripts\refresh.ps1`""
   $t = @((New-ScheduledTaskTrigger -Daily -At 11:30PM), (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME))
   $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
   Register-ScheduledTask -TaskName "FundSense data refresh" -Action $a -Trigger $t -Settings $s
   ```

   (run from the project folder; remove it with `Unregister-ScheduledTask "FundSense data refresh"`). A locally
   running API also refreshes itself as in (1).

The refresh itself (`python -m fundsense.ingest.daily`) refreshes the scheme list, NAVs, Nifty TRI,
expense ratios when a new month is due, and recomputes `fund_metrics` and `fund_rolling`. From the 8th of each
month until last month's portfolios are in, it also tries to load stock holdings; a failure there is logged and
does not fail the run. Every loader upserts and restarts from its
latest stored date minus 7 days, so it is safe to re-run and it catches up after any gap. Each run's log is kept
as a workflow artifact, and a summary row is written to `ingestion_log` (`job = 'daily_refresh'`).

* Run it by hand: GitHub → Actions → Daily data refresh → Run workflow (tick "Also reload expense ratios" to force TER).
* Locally by hand: `python -m fundsense.ingest.daily` (log in `logs/daily_refresh.log`). The workflow writes to the
  database in the `DATABASE_URL` secret, not to a local database.
* Turn it off: Actions → Daily data refresh → ⋯ → Disable workflow.
* GitHub pauses scheduled workflows in repositories with no activity for 60 days; re-enable it there if that happens.

FundSense is a research tool, not investment advice.
