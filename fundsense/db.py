"""Database helpers. Two connection kinds:

* ``connect()``     read/write, used by ingestion and the metrics job.
* ``connect_ro()``  the read-only role, used by every tool the agent calls.
"""
from contextlib import contextmanager

import pandas as pd
import psycopg
from psycopg.rows import dict_row

from fundsense.config import get_settings


@contextmanager
def connect(readonly: bool = False):
    s = get_settings()
    url = s.readonly_database_url if readonly else s.database_url
    with psycopg.connect(url, row_factory=dict_row) as conn:
        if readonly:
            conn.read_only = True
        yield conn


def connect_ro():
    return connect(readonly=True)


def query_df(sql: str, params=None, readonly: bool = True) -> pd.DataFrame:
    with connect(readonly=readonly) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
        cols = [d.name for d in cur.description] if cur.description else []
    return pd.DataFrame(rows, columns=cols)


def log_ingestion(conn, job: str, status: str, rows: int | None = None,
                  source_url: str | None = None, detail: str | None = None) -> None:
    conn.execute(
        "INSERT INTO ingestion_log (job, source_url, rows, status, detail) VALUES (%s,%s,%s,%s,%s)",
        (job, source_url, rows, status, detail),
    )
