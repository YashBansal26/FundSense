"""Database-level safety checks. Run with FUNDSENSE_DB_TESTS=1 against a
database created from db/init (CI does this)."""
import os

import psycopg
import pytest

from fundsense.config import get_settings

pytestmark = pytest.mark.skipif(os.environ.get("FUNDSENSE_DB_TESTS") != "1", reason="needs Postgres")


def sql_conn():
    return psycopg.connect(get_settings().sql_database_url)


def test_pgvector_installed():
    with psycopg.connect(get_settings().database_url) as c:
        assert c.execute("SELECT extname FROM pg_extension WHERE extname='vector'").fetchone()


def test_sql_role_can_read_approved_tables():
    with sql_conn() as c:
        for t in ["schemes", "fund_metrics", "fund_rolling", "latest_holdings", "latest_nav", "latest_ter", "ter_history",
                  "benchmarks"]:
            c.execute(f"SELECT * FROM {t} LIMIT 1")


@pytest.mark.parametrize("table", ["nav_history", "chunks", "documents", "ingestion_log", "benchmark_history",
                                   "portfolio_holdings", "ask_log"])
def test_sql_role_cannot_read_other_tables(table):
    with sql_conn() as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(f"SELECT * FROM {table} LIMIT 1")


def test_sql_role_cannot_write():
    with sql_conn() as c, pytest.raises(psycopg.Error):
        c.execute("INSERT INTO schemes (scheme_code, scheme_name, amc, category) VALUES (1,'x','x','x')")


def test_ro_role_cannot_write():
    with psycopg.connect(get_settings().readonly_database_url) as c, pytest.raises(psycopg.Error):
        c.execute("DELETE FROM nav_history")


def test_sql_role_statement_timeout():
    with sql_conn() as c, pytest.raises(psycopg.errors.QueryCanceled):
        c.execute("SELECT count(*) FROM generate_series(1, 10000000000)")
