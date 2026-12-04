"""AMFI scheme master: parses AMFI's NAVAll.txt and selects the universe.

NAVAll.txt layout (semicolon separated). Current AMFI files (seen Dec 2026) carry Plan and Option
as separate columns; older files had 6 columns with plan/option inside the scheme name. Both parse.

    Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date
    <blank>
    Open Ended Schemes(Equity Scheme - Flexi Cap Fund)      <- category header
    <blank>
    PPFAS Mutual Fund                                       <- AMC header
    <blank>
    122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth;96.5098;02-Dec-2026

Category headers come in two spellings ("Equity Scheme - ..." and "Equity Schemes - ..."), and ELSS is
labelled either "ELSS" or "ELSS- Tax Saver Fund".
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from fundsense.db import connect, log_ingestion
from fundsense.ingest.http import client, request_with_retry

log = logging.getLogger(__name__)

NAVALL_URLS = [
    "https://www.amfiindia.com/spages/NAVAll.txt",
    "https://portal.amfiindia.com/spages/NAVAll.txt",
]
UNIVERSE_FILE = Path(__file__).with_name("universe.yaml")
RAW_DIR = Path("data/raw")
CATEGORY_RE = re.compile(r"^\s*(Open Ended|Close Ended|Interval Fund)[^()]*\((.+)\)\s*$", re.I)
EXCLUDE_WORDS = ("idcw", "dividend", "bonus", "payout", "reinvest", "segregated", "regular")


@dataclass
class SchemeRow:
    scheme_code: int
    isin: str | None
    scheme_name: str
    amc: str
    scheme_type: str
    category_group: str   # e.g. "Equity Scheme"
    category: str         # e.g. "Flexi Cap Fund"
    nav: float | None
    nav_date: str | None
    plan: str = ""
    option: str = ""


def download_navall() -> tuple[str, str]:
    with client() as c:
        last = None
        for url in NAVALL_URLS:
            try:
                r = request_with_retry(c, "GET", url)
                return r.text, url
            except Exception as e:  # try the next mirror
                last = e
                log.warning("NAVAll download failed from %s: %s", url, e)
    raise RuntimeError(f"Could not download NAVAll.txt: {last}")


def parse_navall(text: str) -> list[SchemeRow]:
    rows: list[SchemeRow] = []
    scheme_type = category_group = category = amc = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("Scheme Code"):
            continue
        m = CATEGORY_RE.match(line)
        if m:
            scheme_type = m.group(1).title()
            inner = m.group(2)
            if " - " in inner:
                category_group, category = [p.strip() for p in inner.split(" - ", 1)]
            else:
                category_group, category = inner.strip(), inner.strip()
            continue
        parts = line.split(";")
        if len(parts) >= 6 and parts[0].strip().isdigit():
            isin = parts[1].strip()
            if len(parts) >= 8:   # current layout: name;plan;option;nav;date
                name, plan, option = parts[3].strip(), parts[4].strip(), parts[5].strip()
                nav_s, date_s = parts[6].strip(), parts[7].strip()
            else:                 # older layout: plan/option inside the name
                name, plan, option = parts[3].strip(), "", ""
                nav_s, date_s = parts[4].strip(), parts[5].strip()
            try:
                nav = float(nav_s)
            except ValueError:
                nav = None
            rows.append(SchemeRow(
                scheme_code=int(parts[0]), isin=isin if isin and isin != "-" else None,
                scheme_name=name, amc=amc or "", scheme_type=scheme_type or "",
                category_group=category_group or "", category=category or "",
                nav=nav, nav_date=date_s or None, plan=plan, option=option,
            ))
        elif ";" not in line:
            amc = line  # AMC header line
    return rows


def is_direct_growth(name: str, plan: str = "", option: str = "") -> bool:
    if plan or option:   # current layout: judge on the Plan / Option columns
        p, o = plan.lower(), option.lower()
        return "direct" in p and "growth" in o and not any(w in o for w in EXCLUDE_WORDS)             and "segregated" not in name.lower()
    n = name.lower()
    return "direct" in n and "growth" in n and not any(w in n for w in EXCLUDE_WORDS)


def display_name(r: SchemeRow) -> str:
    """Scheme name with plan and option, e.g. 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth'."""
    if not r.plan and not r.option:
        return r.scheme_name
    return f"{r.scheme_name} - Direct Plan - Growth"


def normalise_category(cat: str) -> str:
    c = cat.strip()
    if c.upper().startswith("ELSS"):
        return "ELSS"
    return c


def select_universe(rows: list[SchemeRow], cfg: dict) -> list[SchemeRow]:
    cats = cfg["categories"]
    amcs = [a.lower() for a in cfg["amcs"]]
    chosen = [
        r for r in rows
        if r.scheme_type == "Open Ended" and r.category_group.lower().startswith("equity")
        and normalise_category(r.category) in cats and r.amc.lower() in amcs
        and is_direct_growth(r.scheme_name, r.plan, r.option)
    ]
    chosen.sort(key=lambda r: (amcs.index(r.amc.lower()), list(cats).index(normalise_category(r.category)), r.scheme_code))
    # round-robin across AMCs so the cap keeps breadth
    by_amc: dict[str, list[SchemeRow]] = {}
    for r in chosen:
        by_amc.setdefault(r.amc.lower(), []).append(r)
    out: list[SchemeRow] = []
    while len(out) < cfg["max_schemes"] and any(by_amc.values()):
        for a in amcs:
            if by_amc.get(a) and len(out) < cfg["max_schemes"]:
                out.append(by_amc[a].pop(0))
    return out


def load_config() -> dict:
    return yaml.safe_load(UNIVERSE_FILE.read_text(encoding="utf-8"))


def run() -> list[SchemeRow]:
    cfg = load_config()
    text, url = download_navall()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / "NAVAll.txt").write_text(text, encoding="utf-8")
    rows = parse_navall(text)
    universe = select_universe(rows, cfg)
    log.info("Parsed %d AMFI schemes; selected %d", len(rows), len(universe))
    with connect() as conn:
        for r in universe:
            conn.execute(
                """INSERT INTO schemes (scheme_code, isin, scheme_name, amc, category, plan, option, benchmark, updated_at)
                   VALUES (%s,%s,%s,%s,%s,'Direct','Growth',%s, now())
                   ON CONFLICT (scheme_code) DO UPDATE SET isin=EXCLUDED.isin, scheme_name=EXCLUDED.scheme_name,
                     amc=EXCLUDED.amc, category=EXCLUDED.category, benchmark=EXCLUDED.benchmark, updated_at=now()""",
                (r.scheme_code, r.isin, display_name(r), r.amc, normalise_category(r.category),
                 cfg["categories"][normalise_category(r.category)]),
            )
        log_ingestion(conn, "amfi_schemes", "ok", len(universe), url)
        conn.commit()
    return universe


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
