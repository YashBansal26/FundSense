"""Nifty Total Return Index history from niftyindices.com.

Endpoint (POST, JSON), as called by the site's own historical-data page (IISLComponet.js, Dec 2026):
  https://www.niftyindices.com/BackPage/getTotalReturnIndexString
  body: {"cinfo": "{'name':'NIFTY 500','startDate':'01-Jan-2020','endDate':'31-Dec-2020','indexName':'NIFTY 500'}"}
Response: [{"Index Name": "Nifty 500", "Date": "31 Dec 2020", "TotalReturnsIndex": "...", "NTR_Value": "..."}]
The site allows at most a 1-year range per request. The older ``Backpage.aspx`` path, which wrapped the
array in {"d": "<JSON string>"}, now returns an error; both response shapes are still parsed.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date, datetime, timedelta

from fundsense.db import connect, log_ingestion
from fundsense.ingest.amfi_schemes import load_config
from fundsense.ingest.http import client, request_with_retry

log = logging.getLogger(__name__)
URLS = [
    "https://www.niftyindices.com/BackPage/getTotalReturnIndexString",
    "https://www.niftyindices.com/Backpage.aspx/getTotalReturnIndexString",
]
HEADERS = {
    "Content-Type": "application/json; charset=UTF-8",
    "Origin": "https://www.niftyindices.com",
    "Referer": "https://www.niftyindices.com/reports/historical-data",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}
WINDOW_DAYS = 360


def parse_tri_response(payload) -> list[tuple[date, float]]:
    if isinstance(payload, list):
        recs = payload
    elif isinstance(payload, dict) and "d" in payload:
        recs = json.loads(payload["d"]) if isinstance(payload["d"], str) else payload["d"]
    else:
        raise ValueError(f"unexpected niftyindices response: {str(payload)[:200]}")
    out = []
    for r in recs:
        raw_date = r.get("Date") or r.get("HistoricalDate")
        raw_val = r.get("TotalReturnsIndex") or r.get("TotalReturnIndex")
        if not raw_date or raw_val in (None, "", "-"):
            continue
        for fmt in ("%d %b %Y", "%d-%b-%Y", "%d %B %Y"):
            try:
                d = datetime.strptime(raw_date.strip(), fmt).date()
                break
            except ValueError:
                d = None
        if d:
            out.append((d, float(str(raw_val).replace(",", ""))))
    return out


def fetch_index(c, name: str, start: date, end: date):
    cur = start
    while cur <= end:
        win_end = min(cur + timedelta(days=WINDOW_DAYS), end)
        cinfo = (f"{{'name':'{name}','startDate':'{cur:%d-%b-%Y}','endDate':'{win_end:%d-%b-%Y}',"
                 f"'indexName':'{name}'}}")
        last_err = None
        for url in URLS:
            try:
                r = request_with_retry(c, "POST", url, json={"cinfo": cinfo})
                rows = parse_tri_response(r.json())
                yield rows, url
                break
            except Exception as e:
                last_err = e
        else:
            raise RuntimeError(f"niftyindices fetch failed for {name}: {last_err}")
        cur = win_end + timedelta(days=1)


def run(years: int = 14, full: bool = False) -> int:
    cfg = load_config()
    names = sorted(set(cfg["categories"].values()) | set(cfg.get("extra_indices", [])))
    end = date.today()
    total = 0
    with client(headers=HEADERS) as c, connect() as conn:
        # warm-up request to obtain cookies, as a browser would
        try:
            c.get("https://www.niftyindices.com/reports/historical-data")
        except Exception:
            pass
        for name in names:
            conn.execute("INSERT INTO benchmarks (index_name, series) VALUES (%s,'TRI') ON CONFLICT DO NOTHING", (name,))
            last = conn.execute("SELECT max(value_date) AS d FROM benchmark_history WHERE index_name=%s",
                                (name,)).fetchone()["d"]
            start = end - timedelta(days=int(years * 365.25))
            if last and not full:
                start = last - timedelta(days=7)
            n = 0
            for rows, _url in fetch_index(c, name, start, end):
                with conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO benchmark_history (index_name, value_date, value) VALUES (%s,%s,%s)
                           ON CONFLICT (index_name, value_date) DO UPDATE SET value=EXCLUDED.value""",
                        [(name, d, v) for d, v in rows],
                    )
                n += len(rows)
            log_ingestion(conn, "nifty_tri", "ok", n, URLS[0], name)
            conn.commit()
            log.info("%s: %d TRI rows", name, n)
            total += n
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=14)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    run(a.years, a.full)
