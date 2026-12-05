# FundSense

An agentic LLM assistant for researching Indian mutual funds. Ask in plain English; answers are built
from real AMFI NAV/TER data, exact metric calculations, and cited SID/KIM documents.

**Core rule: the LLM never does the math or makes up a number.** SQL fetches data, Python calculates
metrics, retrieval finds document text, and the LLM only plans steps and words the answer. A validator
rejects any draft containing a number that is not in a tool output.

## Architecture

```
question ─► precheck (advice / prediction / injection) ─► planner (LLM, JSON) ─► tools
                                                                              ├─ filter_funds  text-to-SQL, guarded, read-only role, approved tables only
                                                                              ├─ get_metrics   Python metrics engine on NAV + Nifty TRI
                                                                              └─ search_docs   pgvector search over SID/KIM chunks (page cited)
         answer ◄─ finalize ◄─ validate numbers ◄─ compose (LLM, tool outputs only) ◄─┘
                     (retry once, then fall back to a tool-only table answer)
```

| Layer | Tech |
|---|---|
| Orchestration | LangGraph (`fundsense/agent/graph.py`) |
| LLM | Gemini (`gemini-3.5-flash-lite`, default) or Groq (`openai/gpt-oss-120b`) via REST, free tiers (`fundsense/agent/llm.py`) |
| Data | PostgreSQL 16 + pgvector (`db/init/`) |
| Embeddings | `BAAI/bge-small-en-v1.5` (384-d) |
| PDF parsing | PyMuPDF, page-aware chunks |
| API | FastAPI (`fundsense/api`) |
| Web app | Next.js 16 + React 19, custom SVG charts with d3-scale/d3-shape (`web/`) |
| Quick UI | Streamlit + Plotly (`fundsense/ui`) |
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

The agent also answers in Hindi and Hinglish: questions are translated for planning, every number still
comes from a tool, and the answer comes back in the user's language.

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

`render.yaml` defines the API, the Next.js web app and the Streamlit UI as Docker web services on Render.
Create a Postgres with pgvector, run `db/init/001_schema.sql` and `db/init/002_roles.sh` against it once,
load it with `python -m fundsense.ingest.run_all`, then set:

| Where | Name | Value |
|---|---|---|
| Render, `fundsense-api` | `DATABASE_URL`, `READONLY_DATABASE_URL`, `SQL_DATABASE_URL` | the owner, `fundsense_ro` and `fundsense_sql` connection strings of the deployed database |
| Render, `fundsense-api` | `GEMINI_API_KEY` and/or `GROQ_API_KEY`, `LLM_PROVIDER`, `RISK_FREE_RATE` | LLM keys, `gemini` or `groq`, current 91-day T-bill yield as a decimal |
| Render, `fundsense-web` | `BACKEND_URL` | public URL of `fundsense-api`, e.g. `https://fundsense-api.onrender.com` (read at build time, so redeploy the web service if it changes) |
| Render, `fundsense-ui` | `API_URL` | the same API URL |
| GitHub → Settings → Secrets and variables → Actions → Secrets | `DATABASE_URL` | owner connection string of the deployed database (needed by the daily refresh) |
| GitHub → same page → Variables (optional) | `RISK_FREE_RATE` | keeps the stored metrics on the same rate as the API |

### Daily data refresh

`.github/workflows/refresh.yml` runs `python -m fundsense.ingest.daily` at 23:45 IST (after AMFI publishes the
day's NAVs) and again at 07:00 IST for late publications. It refreshes the scheme list, NAVs, Nifty TRI,
expense ratios when a new month is due, and recomputes `fund_metrics`. Every loader upserts and restarts from its
latest stored date minus 7 days, so it is safe to re-run and it catches up after any gap. Each run's log is kept
as a workflow artifact, and a summary row is written to `ingestion_log` (`job = 'daily_refresh'`).

* Run it by hand: GitHub → Actions → Daily data refresh → Run workflow (tick "Also reload expense ratios" to force TER).
* Locally: `python -m fundsense.ingest.daily` (log in `logs/daily_refresh.log`).
* Turn it off: Actions → Daily data refresh → ⋯ → Disable workflow.
* GitHub pauses scheduled workflows in repositories with no activity for 60 days; re-enable it there if that happens.

FundSense is a research tool, not investment advice.
