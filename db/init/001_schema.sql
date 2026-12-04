-- FundSense schema. Runs once when the Postgres volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS schemes (
    scheme_code     INTEGER PRIMARY KEY,          -- AMFI scheme code
    isin            TEXT,
    scheme_name     TEXT NOT NULL,
    amc             TEXT NOT NULL,
    category        TEXT NOT NULL,                -- SEBI sub-category, e.g. 'Flexi Cap Fund'
    plan            TEXT NOT NULL DEFAULT 'Direct',
    option          TEXT NOT NULL DEFAULT 'Growth',
    benchmark       TEXT,                          -- index used for comparisons (category proxy)
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS nav_history (
    scheme_code     INTEGER NOT NULL REFERENCES schemes(scheme_code) ON DELETE CASCADE,
    nav_date        DATE NOT NULL,
    nav             NUMERIC(18,6) NOT NULL CHECK (nav > 0),
    PRIMARY KEY (scheme_code, nav_date)
);

CREATE TABLE IF NOT EXISTS ter_history (
    scheme_code     INTEGER NOT NULL REFERENCES schemes(scheme_code) ON DELETE CASCADE,
    month           DATE NOT NULL,                 -- first day of the month
    ter             NUMERIC(6,3) NOT NULL,         -- total expense ratio, percent
    PRIMARY KEY (scheme_code, month)
);

CREATE TABLE IF NOT EXISTS benchmarks (
    index_name      TEXT PRIMARY KEY,              -- e.g. 'NIFTY 500'
    series          TEXT NOT NULL DEFAULT 'TRI',   -- TRI or PRICE
    source          TEXT NOT NULL DEFAULT 'niftyindices.com'
);

CREATE TABLE IF NOT EXISTS benchmark_history (
    index_name      TEXT NOT NULL REFERENCES benchmarks(index_name) ON DELETE CASCADE,
    value_date      DATE NOT NULL,
    value           NUMERIC(18,4) NOT NULL CHECK (value > 0),
    PRIMARY KEY (index_name, value_date)
);

-- Metrics are computed by fundsense.metrics (Python) and stored here so that
-- screening SQL can filter on them. The LLM never writes to this table.
CREATE TABLE IF NOT EXISTS fund_metrics (
    scheme_code         INTEGER NOT NULL REFERENCES schemes(scheme_code) ON DELETE CASCADE,
    period_years        INTEGER NOT NULL,          -- 1, 3 or 5
    as_of               DATE NOT NULL,
    cagr                DOUBLE PRECISION,          -- decimal, 0.12 = 12%
    volatility          DOUBLE PRECISION,
    sharpe              DOUBLE PRECISION,
    sortino             DOUBLE PRECISION,
    max_drawdown        DOUBLE PRECISION,          -- negative decimal
    alpha               DOUBLE PRECISION,
    beta                DOUBLE PRECISION,
    tracking_error      DOUBLE PRECISION,
    benchmark_cagr      DOUBLE PRECISION,
    outperformance      DOUBLE PRECISION,          -- cagr - benchmark_cagr
    risk_free_rate      DOUBLE PRECISION,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scheme_code, period_years)
);

CREATE TABLE IF NOT EXISTS documents (
    document_id     SERIAL PRIMARY KEY,
    scheme_code     INTEGER REFERENCES schemes(scheme_code) ON DELETE SET NULL,
    fund_name       TEXT NOT NULL,
    doc_type        TEXT NOT NULL CHECK (doc_type IN ('SID','KIM')),
    source_url      TEXT NOT NULL,
    doc_date        DATE,
    file_sha256     TEXT UNIQUE,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id        BIGSERIAL PRIMARY KEY,
    document_id     INTEGER NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    page            INTEGER NOT NULL,              -- 1-based PDF page number
    section         TEXT,
    text            TEXT NOT NULL,
    embedding       vector(384) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS nav_history_date ON nav_history (nav_date);

CREATE TABLE IF NOT EXISTS ingestion_log (
    id          BIGSERIAL PRIMARY KEY,
    job         TEXT NOT NULL,
    source_url  TEXT,
    rows        INTEGER,
    status      TEXT NOT NULL,
    detail      TEXT,
    ran_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Convenience views exposed to the text-to-SQL tool.
CREATE OR REPLACE VIEW latest_nav AS
SELECT DISTINCT ON (scheme_code) scheme_code, nav_date, nav
FROM nav_history ORDER BY scheme_code, nav_date DESC;

CREATE OR REPLACE VIEW latest_ter AS
SELECT DISTINCT ON (scheme_code) scheme_code, month, ter
FROM ter_history ORDER BY scheme_code, month DESC;
