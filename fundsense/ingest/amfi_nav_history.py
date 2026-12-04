"""Historical NAVs for the universe.

Primary source: AMFI's NAV history report
  https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?tp=1&frmdt=DD-Mon-YYYY&todt=DD-Mon-YYYY
which returns semicolon-separated rows for every open-ended scheme
(Scheme Code;Scheme Name;ISIN ...;Net Asset Value;Repurchase Price;Sale Price;Date).
We request it in windows of WINDOW_DAYS and keep only universe schemes.

Fallback source (``--source mfapi``): api.mfapi.in, a public mirror of the
same AMFI NAV data keyed by AMFI scheme code. Used only if AMFI's portal is
unreachable; the ingestion_log records which source was used.
"""
from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta

from fundsense.db import connect, log_ingestion
from fundsense.ingest.http import client, request_with_retry

log = logging.getLogger(__name__)

AMFI_HISTORY_URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
MFAPI_URL = "https://api.mfapi.in/mf/{code}"
WINDOW_DAYS = 89
DEFAULT_YEARS = 14  # direct plans began Jan 2013; long history feeds rolling returns and SIP backtests


def _fmt(d: date) -> str:
    return d.strftime("%d-%b-%Y")


def parse_history_report(text: str, wanted: set[int]) -> list[tuple[int, date, float]]:
    out: list[tuple[int, date, float]] = []
    header: list[str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        if parts[0].lower() == "scheme code":
            header = [p.lower() for p in parts]
            continue
        if header is None or not parts[0].isdigit() or len(parts) < len(header):
            continue
        code = int(parts[0])
        if code not in wanted:
            continue
        try:
            nav = float(parts[header.index("net asset value")])
            d = datetime.strptime(parts[header.index("date")], "%d-%b-%Y").date()
        except (ValueError, IndexError):
            continue  # "N.A." NAVs etc.
        if nav > 0:
            out.append((code, d, nav))
    return out


def fetch_amfi(start: date, end: date, wanted: set[int]):
    with client(timeout=300) as c:
        cur = start
        while cur <= end:
            win_end = min(cur + timedelta(days=WINDOW_DAYS), end)
            params = {"tp": "1", "frmdt": _fmt(cur), "todt": _fmt(win_end)}
            r = request_with_retry(c, "GET", AMFI_HISTORY_URL, params=params)
            rows = parse_history_report(r.text, wanted)
            log.info("AMFI %s..%s: %d rows", params["frmdt"], params["todt"], len(rows))
            yield rows, str(r.url)
            cur = win_end + timedelta(days=1)


def fetch_mfapi(codes: list[int], start: date):
    with client() as c:
        for code in codes:
            r = request_with_retry(c, "GET", MFAPI_URL.format(code=code))
            rows = []
            for rec in r.json().get("data", []):
                d = datetime.strptime(rec["date"], "%d-%m-%Y").date()
                nav = float(rec["nav"])
                if d >= start and nav > 0:
                    rows.append((code, d, nav))
            yield rows, MFAPI_URL.format(code=code)


def store(conn, rows) -> int:
    if not rows:
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO nav_history (scheme_code, nav_date, nav) VALUES (%s,%s,%s)
               ON CONFLICT (scheme_code, nav_date) DO UPDATE SET nav = EXCLUDED.nav""",
            rows,
        )
    return len(rows)


def run(source: str = "amfi", years: int = DEFAULT_YEARS, full: bool = False) -> int:
    end = date.today()
    with connect() as conn:
        codes = [r["scheme_code"] for r in conn.execute("SELECT scheme_code FROM schemes").fetchall()]
        last = conn.execute("SELECT max(nav_date) AS d FROM nav_history").fetchone()["d"]
    if not codes:
        raise RuntimeError("No schemes loaded. Run fundsense.ingest.amfi_schemes first.")
    start = end - timedelta(days=int(years * 365.25))
    if last and not full:
        start = last - timedelta(days=7)   # incremental refresh with overlap
    total = 0
    gen = fetch_amfi(start, end, set(codes)) if source == "amfi" else fetch_mfapi(codes, start)
    with connect() as conn:
        for rows, url in gen:
            n = store(conn, rows)
            total += n
            log_ingestion(conn, f"nav_history_{source}", "ok", n, url)
            conn.commit()
    log.info("Stored %d NAV rows from %s", total, source)
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["amfi", "mfapi"], default="amfi")
    ap.add_argument("--years", type=int, default=DEFAULT_YEARS)
    ap.add_argument("--full", action="store_true", help="ignore existing data and reload the whole range")
    a = ap.parse_args()
    run(a.source, a.years, a.full)
