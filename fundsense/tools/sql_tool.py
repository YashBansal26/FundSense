"""filter_funds: plain-English screening -> guarded SQL -> rows."""
from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from fundsense.agent.llm import LLM, extract_sql
from fundsense.config import get_settings
from fundsense.tools.formatting import display_row
from fundsense.tools.sql_guard import UnsafeSQL, validate

SCHEMA_DOC = """
PostgreSQL tables you may query (read-only):

schemes(scheme_code int PK, isin text, scheme_name text, amc text, category text, plan text, option text, benchmark text)
  category values: 'Large Cap Fund','Flexi Cap Fund','Mid Cap Fund','Small Cap Fund','Large & Mid Cap Fund',
                   'Multi Cap Fund','ELSS','Focused Fund','Value Fund'
  benchmark values: 'NIFTY 100','NIFTY 500','NIFTY MIDCAP 150','NIFTY SMALLCAP 250','NIFTY LARGEMIDCAP 250',
                    'NIFTY500 MULTICAP 50:25:25' (category-level benchmark used for comparisons)
  All schemes are Direct Plan - Growth.

fund_metrics(scheme_code int, period_years int (1,3,5), as_of date, cagr, volatility, sharpe, sortino,
             max_drawdown, alpha, beta, tracking_error, benchmark_cagr, outperformance, risk_free_rate)
  Values are DECIMALS: cagr 0.15 means 15%. max_drawdown is NEGATIVE (-0.30 = 30% fall), so a
  "smaller drawdown" means max_drawdown > other.max_drawdown. outperformance = cagr - benchmark_cagr.
  A fund with too little history has no row for that period.

fund_rolling(scheme_code int, window_years int (1,3,5), as_of date, observations int, first_end_date date,
             min_return, median_return, mean_return, max_return, pct_positive, pct_beat_benchmark)
  Rolling returns: every daily trailing window of window_years. Returns are annualised DECIMALS.
  pct_beat_benchmark / pct_positive are FRACTIONS 0..1 (0.8 = beat the benchmark in 80% of windows).
  Use for "consistent" / "rolling return" questions.

latest_holdings(scheme_code int, as_of date, isin text, instrument text, industry text, weight double)
  Latest monthly portfolio disclosure. weight is PERCENT of net assets (3.2 = 3.2%).

latest_ter(scheme_code int, month date, ter numeric)   -- latest total expense ratio in PERCENT (0.75 = 0.75%)
ter_history(scheme_code int, month date, ter numeric)  -- monthly TER history in PERCENT
latest_nav(scheme_code int, nav_date date, nav numeric)
benchmarks(index_name text, series text, source text)
"""

SYSTEM = f"""You translate questions about Indian mutual funds into ONE PostgreSQL SELECT query.
{SCHEMA_DOC}
Rules:
- Output only SQL in a ```sql block. One SELECT statement. No DDL/DML.
- Always select s.scheme_code and s.scheme_name, plus every column used to filter or rank.
- Use ILIKE with % wildcards to match fund names (e.g. scheme_name ILIKE '%parag parikh flexi%').
- Filter categories with an exact equality on s.category using the values listed above, never ILIKE:
  "mid cap funds" means category = 'Mid Cap Fund' and does NOT include 'Large & Mid Cap Fund';
  "large cap" means 'Large Cap Fund' only; "tax saver"/"ELSS" means 'ELSS'.
- Filter AMCs with ILIKE on s.amc (e.g. s.amc ILIKE '%dsp%').
- Use only the tables above. Default period_years is 3 if the question gives none.
- Order results sensibly and LIMIT 50 unless asked otherwise.
"""


def generate_sql(question: str, llm: LLM, error: str | None = None) -> str:
    user = f"Question: {question}"
    if error:
        user += f"\nYour previous query was rejected: {error}\nWrite a corrected query."
    return extract_sql(llm.complete(SYSTEM, user))


def run_sql(sql: str) -> list[dict]:
    s = get_settings()
    with psycopg.connect(s.sql_database_url, row_factory=dict_row) as conn:
        conn.read_only = True
        conn.execute("SET statement_timeout = '5s'")
        rows = conn.execute(sql).fetchall()
    return [dict(r) for r in rows]


def filter_funds(question: str, llm: LLM) -> dict:
    error = None
    for _ in range(2):
        sql = generate_sql(question, llm, error)
        try:
            safe = validate(sql, get_settings().sql_row_limit)
            rows = run_sql(safe)
            return {"tool": "filter_funds", "sql": safe, "row_count": len(rows),
                    "rows": [display_row(r) for r in rows], "raw_rows": rows}
        except UnsafeSQL as e:
            error = str(e)
        except psycopg.Error as e:
            error = f"database error: {str(e).splitlines()[0]}"
    return {"tool": "filter_funds", "error": error, "rows": [], "row_count": 0}
