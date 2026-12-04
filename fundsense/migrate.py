"""Idempotent schema additions for features added after the first release.

db/init only runs when the Postgres volume is created, so new tables are added here instead.
Run with ``python -m fundsense.migrate``; the daily refresh and full ingest also call it.
"""
from __future__ import annotations

import logging
import os

from fundsense.db import connect

log = logging.getLogger(__name__)

STATEMENTS = [
    # rolling returns: distribution of every trailing N-year return, and how often it beat the benchmark
    """CREATE TABLE IF NOT EXISTS fund_rolling (
        scheme_code         INTEGER NOT NULL REFERENCES schemes(scheme_code) ON DELETE CASCADE,
        window_years        INTEGER NOT NULL,          -- 1, 3 or 5
        as_of               DATE NOT NULL,             -- last window end date
        observations        INTEGER NOT NULL,          -- number of daily windows
        first_end_date      DATE NOT NULL,
        min_return          DOUBLE PRECISION,          -- annualised, decimal
        median_return       DOUBLE PRECISION,
        mean_return         DOUBLE PRECISION,
        max_return          DOUBLE PRECISION,
        pct_positive        DOUBLE PRECISION,          -- share of windows with a positive return, 0..1
        pct_beat_benchmark  DOUBLE PRECISION,          -- share of windows beating the benchmark TRI, 0..1
        computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (scheme_code, window_years)
    )""",
    # monthly portfolio disclosures published by each AMC
    """CREATE TABLE IF NOT EXISTS portfolio_holdings (
        scheme_code     INTEGER NOT NULL REFERENCES schemes(scheme_code) ON DELETE CASCADE,
        as_of           DATE NOT NULL,                 -- portfolio date in the disclosure
        isin            TEXT NOT NULL,
        instrument      TEXT NOT NULL,
        industry        TEXT,
        weight          DOUBLE PRECISION NOT NULL,     -- percent of net assets, 3.25 = 3.25%
        source_url      TEXT NOT NULL,
        PRIMARY KEY (scheme_code, as_of, isin)
    )""",
    "CREATE INDEX IF NOT EXISTS portfolio_holdings_isin ON portfolio_holdings (isin)",
    """CREATE OR REPLACE VIEW latest_holdings AS
       SELECT h.* FROM portfolio_holdings h
       JOIN (SELECT scheme_code, max(as_of) AS as_of FROM portfolio_holdings GROUP BY scheme_code) m
         USING (scheme_code, as_of)""",
    # one row per /ask call: latency, tokens and estimated cost, for the public stats page
    """CREATE TABLE IF NOT EXISTS ask_log (
        id              BIGSERIAL PRIMARY KEY,
        asked_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
        question        TEXT NOT NULL,
        language        TEXT,
        intents         TEXT,
        provider        TEXT,
        model           TEXT,
        llm_calls       INTEGER,
        input_tokens    INTEGER,
        output_tokens   INTEGER,
        cost_usd        DOUBLE PRECISION,
        latency_s       DOUBLE PRECISION,
        validation_ok   BOOLEAN,
        refusal_type    TEXT,
        errors          INTEGER,
        trace_id        TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ask_log_time ON ask_log (asked_at)",
]


def grants() -> list[str]:
    ro = os.environ.get("READONLY_USER", "fundsense_ro")
    sq = os.environ.get("SQL_USER", "fundsense_sql")
    return [
        f"""DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ro}') THEN
                GRANT SELECT ON fund_rolling, portfolio_holdings, latest_holdings, ask_log TO {ro};
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{sq}') THEN
                GRANT SELECT ON fund_rolling, latest_holdings TO {sq};
              END IF;
            END $$""",
    ]


def migrate() -> None:
    with connect() as conn:
        for sql in STATEMENTS + grants():
            conn.execute(sql)
        conn.commit()
    log.info("schema up to date")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    migrate()
