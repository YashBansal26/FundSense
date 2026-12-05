"""Monthly portfolio disclosures from each AMC: stock-level holdings for every scheme we track.

SEBI requires every AMC to publish each scheme's full portfolio within 10 days of month end, as Excel files
on its own website. The layouts differ, but every file has a header row with the instrument name, ISIN and
"% to Net Assets", and a scheme name above it. ``parse_workbook`` finds those blocks wherever they are;
``data/portfolios.yaml`` says where each AMC publishes its files.

Run: python -m fundsense.ingest.portfolios [--month 2026-10] [--amc HDFC]
"""
from __future__ import annotations

import argparse
import calendar
import difflib
import io
import json
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd
import yaml

from fundsense.db import connect, log_ingestion
from fundsense.ingest.http import client
from fundsense.tools.funds import _key

log = logging.getLogger(__name__)
CONFIG = Path(__file__).resolve().parents[2] / "data" / "portfolios.yaml"

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")
WEIGHT_HDR = re.compile(r"percent(age)?\s*(to|of)\s*(the\s*)?(net\s*assets?|nav|aum)|%\s*(to|of)\s*(the\s*)?(net\s*assets?|nav|aum)|%\s*(to|of)\s*net|net\s*assets?\s*%|% of nav|^%\s*to\s*nav", re.I)
NAME_HDR = re.compile(r"name of (the )?(instrument|security|issuer)|^instrument|^security|^company|^name$|issuer name", re.I)
INDUSTRY_HDR = re.compile(r"industry|sector|rating", re.I)
DATE_RE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s,.-]*(january|february|march|april|may|june|july|august|september|october|november|december)[\s,.-]*(\d{4})"
                     r"|(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{4})", re.I)
FILE_LINK = re.compile(r"https?://[^\"\s<>]+?\.(?:zip|xlsx|xls)\b", re.I)
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}


@dataclass
class Holding:
    scheme_title: str
    as_of: date | None
    isin: str
    instrument: str
    industry: str | None
    weight: float          # percent of net assets


def _cell(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()


ISO_RE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")


def _find_date(text: str) -> date | None:
    iso = ISO_RE.search(text)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            pass
    m = DATE_RE.search(text)
    if not m:
        return None
    try:
        if m.group(1):
            return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
        return date(int(m.group(6)), MONTHS[m.group(4).lower()], int(m.group(5)))
    except ValueError:
        return None


def clean_name(name: str) -> str:
    """Drop footnote markers some AMCs append to names ("HDFC Bank Ltd.£", "Infosys Ltd*")."""
    return re.sub(r"[\s£$#*^@~†‡¥€%&]+$", "", " ".join(name.split()))


def _header(row: list[str]) -> dict | None:
    """Column positions if this row is a holdings header."""
    isin = next((i for i, c in enumerate(row) if c.lower().replace(" ", "") in ("isin", "isincode", "isinno", "isinno.")), None)
    weight = next((i for i, c in enumerate(row) if WEIGHT_HDR.search(c.replace("\n", " "))), None)
    if isin is None or weight is None:
        return None
    name = next((i for i, c in enumerate(row) if NAME_HDR.search(c.replace("\n", " ")) and i != isin), None)
    industry = next((i for i, c in enumerate(row) if INDUSTRY_HDR.search(c) and i not in (isin, weight)), None)
    return {"isin": isin, "weight": weight, "name": name if name is not None else max(0, isin - 1), "industry": industry}


def _title_above(rows: list[list[str]], hdr_idx: int, sheet: str) -> str:
    """Nearest text above the header that names a scheme."""
    for j in range(hdr_idx - 1, max(-1, hdr_idx - 12), -1):
        for k, c in enumerate(rows[j]):
            if re.fullmatch(r"(scheme|fund)\s*name\s*:?", c, re.I):      # "SCHEME NAME :" | value in a later cell
                nxt = next((x for x in rows[j][k + 1:] if x), "")
                if nxt:
                    return nxt
            for line in c.splitlines() or [c]:      # some AMCs stack "X Mutual Fund\nX Large Cap Fund\n..." in one cell
                line = line.strip()
                if re.search(r"\b(fund|scheme|plan)\b", line, re.I) \
                        and not re.search(r"portfolio statement|mutual fund$|^\W*an open[- ]?ended|suitable for|investors should"
                                          r"|risk-?o-?meter|^[•*\-]|investing predominantly", line, re.I) \
                        and len(line) < 250:
                    return line
    return sheet


def parse_sheet(df: pd.DataFrame, sheet: str) -> list[Holding]:
    rows = [[_cell(v) for v in r] for r in df.itertuples(index=False)]
    out: list[Holding] = []
    hdr, title, as_of, block = None, sheet, None, []
    sheet_date = next((d for r in rows[:15] for c in r if (d := _find_date(c))), None)

    def flush():
        if not block:
            return
        total = sum(h.weight for h in block)
        scale = 100.0 if total <= 1.6 else 1.0          # some AMCs give fractions (0.0749), most give percent
        for h in block:
            h.weight *= scale
        out.extend(block)

    for i, row in enumerate(rows):
        h = _header(row)
        if h:
            flush()
            block = []
            hdr = h
            title = _title_above(rows, i, sheet)
            as_of = next((d for r in rows[max(0, i - 12):i] for c in r if (d := _find_date(c))), None) or sheet_date
            continue
        if not hdr:
            continue
        isin = row[hdr["isin"]].upper().replace(" ", "") if hdr["isin"] < len(row) else ""
        if not ISIN_RE.match(isin):
            continue
        try:
            w = float(str(row[hdr["weight"]]).replace("%", "").replace(",", "").strip())
        except (ValueError, IndexError):
            continue
        name = row[hdr["name"]] if hdr["name"] < len(row) else ""
        if not name:   # some layouts put the name one column to the left of where the header sits
            name = next((c for c in row[:hdr["isin"]][::-1] if c and not re.fullmatch(r"[A-Z0-9]{4,8}", c)), "")
        ind = row[hdr["industry"]] if hdr["industry"] is not None and hdr["industry"] < len(row) else None
        block.append(Holding(title, as_of, isin, clean_name(name)[:300], (ind or None) and ind[:120], w))
    flush()
    return out


def parse_workbook(content: bytes, filename: str = "") -> list[Holding]:
    """Every holdings block in an .xlsx / .xls file, or in the spreadsheets inside a .zip."""
    if content[:2] == b"PK" and not filename.lower().endswith((".xlsx", ".xlsm")):
        try:
            zf = zipfile.ZipFile(io.BytesIO(content))
            if not any(n.startswith("xl/") for n in zf.namelist()):
                out = []
                for n in zf.namelist():
                    if n.lower().endswith((".xlsx", ".xls", ".xlsm")):
                        out += parse_workbook(zf.read(n), n)
                return out
        except zipfile.BadZipFile:
            pass
    engine = "xlrd" if content[:4] == b"\xd0\xcf\x11\xe0" else "openpyxl"
    sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, engine=engine)
    out = []
    for name, df in sheets.items():
        out += parse_sheet(df, str(name))
    return out


# ---------------------------------------------------------------- matching to our schemes
def _scheme_key(title: str) -> str:
    """Comparable key for a scheme name from a disclosure title or from our schemes table."""
    t = re.sub(r"^\s*(scheme\s*name|scheme|fund\s*name)\s*:\s*", "", title, flags=re.I)
    t = re.sub(r"\(.*?\)", " ", t, flags=re.S)                       # "(An open ended equity scheme ...)"
    t = re.sub(r"\b(direct|regular)\b\s*(plan)?.*$", " ", t, flags=re.I)  # "- Direct Plan - Growth"
    t = re.split(r"portfolio statement|monthly portfolio|as on\b", t, flags=re.I)[0]
    return _key(t)


def match_schemes(titles: list[str], schemes: list[dict], amc_words: list[str]) -> dict[str, int]:
    """Map disclosure block titles to our scheme codes (same AMC only, close name match)."""
    keys = {}
    for s in schemes:
        k = _scheme_key(s["scheme_name"])
        for w in amc_words:
            k = re.sub(rf"\b{re.escape(w)}\b", " ", k)
        keys[" ".join(k.split())] = s["scheme_code"]
    out = {}
    for t in titles:
        k = _scheme_key(t)
        for w in amc_words:
            k = re.sub(rf"\b{re.escape(w)}\b", " ", k)
        k = " ".join(k.split())
        if not k:
            continue
        if k in keys:
            out[t] = keys[k]
            continue
        best = difflib.get_close_matches(k, list(keys), n=1, cutoff=0.86)
        if best:
            out[t] = keys[best[0]]
    return out


# ---------------------------------------------------------------- download + store
def month_vars(month: date) -> dict:
    last = calendar.monthrange(month.year, month.month)[1]
    nxt = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    sfx = "th" if 11 <= last <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(last % 10, "th")
    return {"year": month.year, "mm": f"{month.month:02d}", "m": month.month, "Month": calendar.month_name[month.month],
            "month": calendar.month_name[month.month].lower(), "MONTH": calendar.month_name[month.month].upper(),
            "Mon": calendar.month_abbr[month.month], "mon": calendar.month_abbr[month.month].lower(),
            "MON": calendar.month_abbr[month.month].upper(), "dd": last, "ord": sfx, "yy": f"{month.year % 100:02d}",
            "next_year": nxt.year, "next_mm": f"{nxt.month:02d}"}


def load_config() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for x in obj.values():
            yield from _walk(x)
    elif isinstance(obj, list):
        for x in obj:
            yield from _walk(x)


HREF = re.compile(r"""href\s*=\s*["']([^"'<>]+)["']""", re.I)


def page_links(c, page: str, pattern: str) -> list[str]:
    """Spreadsheet links on an AMC's disclosure page whose address matches this month's pattern."""
    html = c.get(page).text.replace("\\/", "/")
    rel = HREF.findall(html) + re.findall(r"""["'](-?/[^"'<>\n]+?\.(?:xlsx?|zip))["']""", html, re.I)
    found = [urljoin(page, re.sub(r"^-/", "/-/", h.replace("&amp;", "&")).replace(" ", "%20")) for h in rel]
    found += FILE_LINK.findall(html)
    rx = re.compile(pattern, re.I)
    return list(dict.fromkeys(u for u in found if rx.search(unquote(u)) and re.search(r"\.(xlsx?|zip)\b", u, re.I)))


def file_scheme_name(url: str) -> str:
    """Scheme name from a per-scheme file name: '.../hsbc-small-cap-fund-31-october-2026.xlsx' -> 'hsbc small cap fund'."""
    name = re.sub(r"[-_]+", " ", unquote(url.rsplit("/", 1)[-1]).rsplit(".", 1)[0])
    return re.split(r"\b\d{1,2} (?:[a-z]+ )?\d{4}\b|\b\d{8}\b|\b\d{1,2}\s*[a-z]{3,9}\s*\d{2,4}\b", name, flags=re.I)[0].strip()


def listing_files(c, spec: dict, v: dict, mine: list[dict], strip_words: list[str]) -> dict[str, int]:
    """AMCs that publish one file per scheme behind a JSON listing: {file url: our scheme code} for this month."""
    body = json.loads(json.dumps(spec.get("body") or {}))
    r = c.post(spec["url"], json=body) if spec.get("method", "POST").upper() == "POST" else c.get(spec["url"])
    data = r.json()
    if isinstance(data, dict) and isinstance(data.get("d"), str):
        data = json.loads(data["d"])
    want = f"{v['Month']} {v['year']}".lower()
    titles: dict[str, str] = {}
    for d in _walk(data):
        t, u = d.get(spec.get("title_key", "Title")), d.get(spec.get("url_key", "URL"))
        if isinstance(t, str) and isinstance(u, str) and want in t.lower() and FILE_LINK.match(urljoin(spec["url"], u)):
            name = re.split(r"\bfor\b", t, maxsplit=1, flags=re.I)[-1]
            titles[name.strip()] = urljoin(spec["url"], u)
    mapping = match_schemes(list(titles), mine, strip_words)
    return {titles[t]: code for t, code in mapping.items()}


def store(conn,code: int, holdings: list[Holding], as_of: date, url: str) -> int:
    rows = {}
    for h in holdings:
        rows[h.isin] = (code, h.as_of or as_of, h.isin, h.instrument, h.industry, h.weight, url)
    conn.execute("DELETE FROM portfolio_holdings WHERE scheme_code=%s AND as_of=%s", (code, as_of))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO portfolio_holdings (scheme_code, as_of, isin, instrument, industry, weight, source_url)
               VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (scheme_code, as_of, isin) DO UPDATE SET weight = EXCLUDED.weight + portfolio_holdings.weight""",
            [(c, as_of, i, n, ind, w, u) for (c, _d, i, n, ind, w, u) in rows.values()],
        )
    return len(rows)


def run(month: date | None = None, only: str | None = None) -> dict:
    """Load the latest available month (or ``month``) for every AMC in the config. Returns a status per AMC."""
    cfg = load_config()
    today = date.today()
    candidates = [month] if month else [
        date(today.year - (today.month <= k), (today.month - k - 1) % 12 + 1, 1) for k in (1, 2)
    ]
    with connect() as conn:
        schemes = conn.execute("SELECT scheme_code, scheme_name, amc FROM schemes").fetchall()
    status: dict[str, str] = {}
    with client(timeout=120) as c:
        for amc, spec in cfg["amcs"].items():
            if only and only.lower() not in amc.lower():
                continue
            mine = [s for s in schemes if spec["amc_match"].lower() in s["amc"].lower()]
            if not mine:
                continue
            done = False
            for m in candidates:
                v = month_vars(m)
                as_of = date(m.year, m.month, v["dd"])
                if spec.get("per_scheme"):
                    urls = [u.format(**v, scheme=n) for u in spec["urls"] for n in spec["per_scheme"]]
                else:
                    urls = [u.format(**v) for u in spec["urls"]]
                holdings, used, errors = [], [], []
                if spec.get("json"):
                    try:
                        r = c.get(spec["json"].format(**v))
                        urls += list(dict.fromkeys(FILE_LINK.findall(r.text.replace("\\/", "/"))))
                    except Exception as e:
                        errors.append(f"{type(e).__name__} {spec['json']}: {str(e)[:120]}")
                url_code: dict[str, int] = {}
                if spec.get("page"):
                    try:
                        links = page_links(c, spec["page"], spec["pattern"].format(**v))
                        if spec.get("match_filenames"):     # one file per scheme: fetch only ours
                            names = {file_scheme_name(u): u for u in links}
                            for t, code in match_schemes(list(names), mine, spec.get("strip_words", [])).items():
                                url_code[names[t]] = code
                            links = list(url_code)
                        urls += links
                    except Exception as e:
                        errors.append(f"{type(e).__name__} {spec['page']}: {str(e)[:120]}")
                if spec.get("listing"):
                    try:
                        url_code |= listing_files(c, spec["listing"], v, mine, spec.get("strip_words", []))
                        urls += list(url_code)
                    except Exception as e:
                        errors.append(f"{type(e).__name__} listing: {str(e)[:120]}")
                for url in urls:
                    if spec.get("first_hit") and used:      # alternative names for one consolidated file
                        break
                    try:
                        r = c.get(url, headers=spec.get("headers") or {})
                        if r.status_code != 200 or len(r.content) < 2000:
                            errors.append(f"{r.status_code} {url}")
                            continue
                        hs = parse_workbook(r.content, url.split("?")[0])
                        for h in hs:
                            h.scheme_title = h.scheme_title or ""
                        holdings += [(h, url) for h in hs]
                        used.append(url)
                    except Exception as e:
                        errors.append(f"{type(e).__name__} {url}: {str(e)[:120]}")
                if not holdings:
                    continue
                titles = sorted({h.scheme_title for h, _ in holdings})
                mapping = match_schemes(titles, mine, spec.get("strip_words", []))
                by_code: dict[int, list] = {}
                for h, url in holdings:
                    code = url_code.get(url) or mapping.get(h.scheme_title)
                    if code:
                        by_code.setdefault(code, []).append((h, url))
                with connect() as conn:
                    for code, items in by_code.items():
                        store(conn, code, [h for h, _ in items], as_of, items[0][1])
                    log_ingestion(conn, "portfolio_holdings", "ok", sum(len(v) for v in by_code.values()),
                                  used[0] if used else None, f"{amc} {as_of}: {len(by_code)}/{len(mine)} schemes")
                    conn.commit()
                missing = [s["scheme_name"] for s in mine if s["scheme_code"] not in by_code]
                status[amc] = f"{as_of}: {len(by_code)}/{len(mine)} schemes" + (f"; not found: {missing}" if missing else "")
                done = True
                break
            if not done:
                status[amc] = "no file could be fetched or parsed" + (f" ({errors[:2]})" if errors else "")
            log.info("%s: %s", amc, status[amc])
    return status


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", help="YYYY-MM; default is the latest month with files")
    ap.add_argument("--amc")
    a = ap.parse_args()
    m = date.fromisoformat(a.month + "-01") if a.month else None
    for k, v in run(m, a.amc).items():
        print(f"{k:16} {v}")
