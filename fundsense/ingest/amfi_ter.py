"""Total expense ratios from AMFI's TER page (https://www.amfiindia.com/ter-of-mf-schemes).

The page (Next.js, checked Dec 2026) is backed by these endpoints:
  GET /api/populate-ter-month?year=YYYY-YYYY  -> [{MonthYear, MonthNumber: "MM-YYYY"}, ...]
  GET /api/populate-te-rdata-revised?MF_ID=All&Month=MM-YYYY&strCat=-1&strType=-1&excel=true
      -> the whole month as one .xlsx (the JSON form of the same call is paged, max 100 rows a page)

The sheet has one row per scheme per day:
  NSDL Scheme Code | Scheme Name | Scheme Type | Scheme Category | TER Date |
  Regular Plan - ... - Total TER (%) | Direct Plan - Base Expense Ratio (BER) (%) | ... | Direct Plan - Total TER (%)

AMFI's TER data carries NO ISIN and no AMFI scheme code, only the NSDL scheme code and the scheme name
without plan/option (e.g. "Parag Parikh Flexi Cap Fund"). Records are therefore matched to our schemes
on the normalised base scheme name, restricted to equity categories, and only when the match is
unique on both sides. Each month stores the Direct plan Total TER in force on the last TER date of
that month. Raw files are kept in data/raw/ter/ for audit.
"""
from __future__ import annotations

import argparse
import io
import logging
import re
from datetime import date
from pathlib import Path

import pandas as pd

from fundsense.db import connect, log_ingestion
from fundsense.ingest.http import client, request_with_retry

log = logging.getLogger(__name__)
BASE = "https://www.amfiindia.com"
HEADERS = {"Referer": f"{BASE}/ter-of-mf-schemes", "Accept": "application/json, text/plain, */*"}
RAW_DIR = Path("data/raw/ter")
PLAN_SUFFIX_RE = re.compile(r"\s*-\s*direct plan\s*-\s*growth\s*$", re.I)


def financial_years(n: int) -> list[str]:
    today = date.today()
    start = today.year if today.month >= 4 else today.year - 1
    return [f"{y}-{y + 1}" for y in range(start, start - n, -1)]


def norm_name(name: str) -> str:
    """'Parag Parikh Flexi Cap Fund - Direct Plan - Growth' -> 'paragparikhflexicapfund'."""
    n = PLAN_SUFFIX_RE.sub("", str(name)).lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", n)


def _col(df: pd.DataFrame, *must: str) -> str:
    """Column whose lower-cased header contains every fragment in ``must``."""
    for c in df.columns:
        lc = str(c).lower()
        if all(m in lc for m in must):
            return c
    raise KeyError(f"no column containing {must}; columns: {list(df.columns)}")


def parse_ter_sheet(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per scheme: scheme_name, category, ter_date, direct_ter (latest date in the file)."""
    name_c, cat_c, date_c = _col(df, "scheme name"), _col(df, "scheme category"), _col(df, "ter date")
    ter_c = _col(df, "direct", "total ter")
    out = pd.DataFrame({
        "scheme_name": df[name_c].astype(str).str.strip(),
        "category": df[cat_c].astype(str).str.strip(),
        "ter_date": pd.to_datetime(df[date_c], errors="coerce"),
        "direct_ter": pd.to_numeric(df[ter_c], errors="coerce"),
    }).dropna(subset=["ter_date", "direct_ter"])
    out = out[(out["direct_ter"] >= 0) & (out["direct_ter"] < 5)]
    out = out.sort_values("ter_date").groupby("scheme_name", as_index=False).last()
    return out


def match_schemes(ter: pd.DataFrame, schemes: list[dict]) -> tuple[list[tuple[int, float]], list[str]]:
    """Unique normalised-name matches between equity TER rows and our schemes."""
    eq = ter[ter["category"].str.lower().str.startswith("equity")].copy()
    eq["key"] = eq["scheme_name"].map(norm_name)
    dup_keys = set(eq["key"][eq["key"].duplicated(keep=False)])
    by_key = {r.key: r.direct_ter for r in eq.itertuples() if r.key not in dup_keys}
    ours: dict[str, list[int]] = {}
    for s in schemes:
        ours.setdefault(norm_name(s["scheme_name"]), []).append(s["scheme_code"])
    matched, unmatched = [], []
    for key, codes in ours.items():
        if len(codes) == 1 and key in by_key:
            matched.append((codes[0], float(by_key[key])))
        else:
            unmatched.extend(s["scheme_name"] for s in schemes if s["scheme_code"] in codes)
    return matched, unmatched


def fetch_month(c, month_number: str) -> tuple[pd.DataFrame, str]:
    mm, yyyy = month_number.split("-")
    params = {"MF_ID": "All", "Month": month_number, "strCat": "-1", "strType": "-1", "excel": "true"}
    r = request_with_retry(c, "GET", f"{BASE}/api/populate-te-rdata-revised", params=params)
    (RAW_DIR / f"{yyyy}-{mm}.xlsx").write_bytes(r.content)
    return pd.read_excel(io.BytesIO(r.content)), str(r.url)


def list_months(c, fy: str) -> list[str]:
    data = request_with_retry(c, "GET", f"{BASE}/api/populate-ter-month", params={"year": fy}).json()
    if isinstance(data, list) and data and isinstance(data[0], dict) and "data" in data[0]:
        data = data[0]["data"]
    return [m["MonthNumber"] for m in data]


def run(years: int = 2) -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        schemes = conn.execute("SELECT scheme_code, scheme_name FROM schemes").fetchall()
    if not schemes:
        raise RuntimeError("No schemes loaded. Run fundsense.ingest.amfi_schemes first.")
    total = 0
    seen: set[str] = set()
    with client(headers=HEADERS, timeout=300) as c, connect() as conn:
        for fy in financial_years(years):
            for month_number in list_months(c, fy):
                if month_number in seen:   # AMFI's month list for a year can overlap other years
                    continue
                seen.add(month_number)
                mm, yyyy = month_number.split("-")
                df, url = fetch_month(c, month_number)
                ter = parse_ter_sheet(df)
                rows, unmatched = match_schemes(ter, schemes)
                month_start = date(int(yyyy), int(mm), 1)
                with conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO ter_history (scheme_code, month, ter) VALUES (%s,%s,%s)
                           ON CONFLICT (scheme_code, month) DO UPDATE SET ter=EXCLUDED.ter""",
                        [(code, month_start, ter_v) for code, ter_v in rows],
                    )
                log_ingestion(conn, "amfi_ter", "ok", len(rows), url,
                              f"unmatched: {'; '.join(unmatched)}"[:4000] if unmatched else None)
                conn.commit()
                log.info("TER %s: %d schemes in file, %d matched, %d unmatched", month_number, len(ter),
                         len(rows), len(unmatched))
                total += len(rows)
    return total


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=2, help="financial years to load")
    run(ap.parse_args().years)
