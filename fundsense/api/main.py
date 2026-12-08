"""FastAPI backend for FundSense."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from fundsense import holdings as holdings_mod
from fundsense import observability
from fundsense.agent.graph import answer
from fundsense.db import query_df
from fundsense.metrics.service import compute_for_scheme, load_benchmark, load_nav, rolling_for_scheme, sip_for_scheme
from fundsense.tools.formatting import display_row

app = FastAPI(title="FundSense API", version="0.2.0")


@app.on_event("startup")
def _schema() -> None:
    try:  # add new tables on deploys that predate them; harmless if they exist
        from fundsense.migrate import migrate
        migrate()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("migration skipped: %s", e)


@app.on_event("startup")
def _auto_refresh() -> None:
    # checks now and every few hours; refreshes in the background when the NAVs are behind AMFI
    from fundsense.ingest.freshness import refresher
    refresher.start()


app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@app.get("/health")
def health():
    try:
        df = query_df("SELECT (SELECT count(*) FROM schemes) AS schemes, (SELECT max(nav_date) FROM nav_history) AS nav_as_of, "
                      "(SELECT count(*) FROM documents) AS documents")
        out = {"status": "ok", **{k: (str(v) if v is not None else None) for k, v in df.iloc[0].items()}}
    except Exception as e:
        return {"status": "degraded", "error": str(e)[:200]}
    from fundsense.ingest.freshness import expected_nav_date, refresher
    out["expected_nav"] = expected_nav_date().isoformat()
    out["stale"] = out.get("nav_as_of") is not None and out["nav_as_of"] < out["expected_nav"]
    try:  # ingestion_log is not granted to the read-only role
        last = query_df("SELECT max(ran_at) AS t FROM ingestion_log WHERE job = 'daily_refresh' AND status = 'ok'",
                        readonly=False).iloc[0]["t"]
        out["last_refresh"] = None if last is None or pd.isna(last) else pd.Timestamp(last).isoformat()
    except Exception:
        out["last_refresh"] = None
    out.update(refresher.status())
    return out


@app.post("/ask")
def ask(req: AskRequest):
    result = answer(req.question)
    observability.log_ask(result)
    return result


@app.get("/stats")
def stats(days: int = Query(30, ge=1, le=365)):
    """Aggregate latency, token and cost figures for recent answers. No question text is returned."""
    return observability.stats(days)


@app.get("/eval")
def eval_results():
    """The offline benchmark summary committed in eval/final_summary.json."""
    path = Path(__file__).resolve().parents[2] / "eval" / "final_summary.json"
    if not path.exists():
        raise HTTPException(404, "no eval results")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/funds")
def funds(category: str | None = None):
    sql = """SELECT s.scheme_code, s.scheme_name, s.amc, s.category, s.benchmark, t.ter
             FROM schemes s LEFT JOIN latest_ter t USING (scheme_code)"""
    params = None
    if category:
        sql += " WHERE s.category = %s"
        params = (category,)
    df = query_df(sql + " ORDER BY s.scheme_name", params)
    return df.astype(object).where(df.notna(), None).to_dict("records")


@app.get("/funds/{scheme_code}")
def fund_detail(scheme_code: int):
    info = query_df("""SELECT s.scheme_code, s.isin, s.scheme_name, s.amc, s.category, s.plan, s.option, s.benchmark,
                              t.ter, t.month AS ter_month, n.nav, n.nav_date
                       FROM schemes s LEFT JOIN latest_ter t USING (scheme_code)
                       LEFT JOIN latest_nav n USING (scheme_code) WHERE s.scheme_code = %s""", (scheme_code,))
    if info.empty:
        raise HTTPException(404, "unknown scheme")
    row = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in _records(info)[0].items()}
    m = query_df("""SELECT period_years, as_of, cagr, volatility, sharpe, sortino, max_drawdown, alpha, beta,
                           tracking_error, benchmark_cagr, outperformance, risk_free_rate
                    FROM fund_metrics WHERE scheme_code = %s ORDER BY period_years""", (scheme_code,))
    metrics = [{"raw": r, "display": display_row(r)} for r in _records(m)]
    for x in metrics:
        x["raw"]["as_of"] = str(x["raw"]["as_of"])
        x["display"]["as_of"] = x["raw"]["as_of"]
    docs = query_df("""SELECT doc_type, source_url, doc_date,
                              (SELECT count(*) FROM chunks c WHERE c.document_id = d.document_id) AS chunks
                       FROM documents d WHERE scheme_code = %s ORDER BY doc_type DESC""", (scheme_code,))
    docs_list = [{**r, "doc_date": str(r["doc_date"]) if r["doc_date"] else None} for r in _records(docs)]
    roll = query_df("""SELECT window_years, as_of, observations, first_end_date, min_return, median_return,
                              mean_return, max_return, pct_positive, pct_beat_benchmark
                       FROM fund_rolling WHERE scheme_code = %s ORDER BY window_years""", (scheme_code,))
    rolling = [{"raw": {**r, "as_of": str(r["as_of"]), "first_end_date": str(r["first_end_date"])},
                "display": {**display_row(r), "as_of": str(r["as_of"]), "first_end_date": str(r["first_end_date"])}}
               for r in _records(roll)]
    return {**row, "metrics": metrics, "rolling": rolling, "documents": docs_list}


def _records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict("records")


@app.get("/funds/{scheme_code}/nav")
def nav(scheme_code: int, years: int = Query(5, ge=1, le=10)):
    s = load_nav(scheme_code)
    if s.empty:
        raise HTTPException(404, "no NAV data for this scheme")
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    drawdown = s / s.cummax() - 1  # underwater curve over the window, for charts
    return {"scheme_code": scheme_code, "dates": [d.date().isoformat() for d in s.index], "nav": s.round(4).tolist(),
            "drawdown": drawdown.round(5).tolist()}


@app.get("/benchmarks/{index_name}")
def benchmark(index_name: str, years: int = Query(5, ge=1, le=10)):
    s = load_benchmark(index_name)
    if s.empty:
        raise HTTPException(404, "no data for this index")
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    return {"index_name": index_name, "dates": [d.date().isoformat() for d in s.index], "value": s.round(2).tolist()}


@app.get("/funds/{scheme_code}/metrics")
def metrics(scheme_code: int, years: int = Query(3, ge=1, le=10), benchmark: str | None = None):
    m = compute_for_scheme(scheme_code, years, benchmark).to_dict()
    return {"raw": m, "display": display_row(m)}


@app.get("/scatter")
def scatter(period_years: int = 3, category: str | None = None):
    sql = """SELECT s.scheme_code, s.scheme_name, s.amc, s.category, s.benchmark, t.ter, m.as_of, m.cagr,
                    m.volatility, m.max_drawdown, m.sharpe, m.sortino, m.alpha, m.beta, m.benchmark_cagr,
                    m.outperformance, m.risk_free_rate
             FROM fund_metrics m JOIN schemes s USING (scheme_code) LEFT JOIN latest_ter t USING (scheme_code)
             WHERE m.period_years = %s"""
    params: list = [period_years]
    if category:
        sql += " AND s.category = %s"
        params.append(category)
    df = query_df(sql, params)
    return df.astype(object).where(df.notna(), None).to_dict("records")


def _thin(s: pd.Series, max_points: int = 700) -> pd.Series:
    """Keep every k-th point (and the last) so long daily series stay light for charts."""
    if len(s) <= max_points:
        return s
    k = -(-len(s) // max_points)
    keep = s.iloc[::k]
    return keep if keep.index[-1] == s.index[-1] else pd.concat([keep, s.iloc[-1:]])


@app.get("/funds/{scheme_code}/rolling")
def rolling(scheme_code: int, years: int = Query(3, ge=1, le=5)):
    summary, fund, bench, bench_name = rolling_for_scheme(scheme_code, years)
    d = summary.to_dict()
    out = {"scheme_code": scheme_code, "window_years": years, "benchmark": bench_name,
           "raw": d, "display": display_row(d), "dates": [], "fund": [], "bench": []}
    if fund.empty:
        return out
    both = pd.concat({"f": fund, "b": bench if bench is not None else pd.Series(dtype="float64")}, axis=1)
    both = both[both["f"].notna()]
    both = both.loc[_thin(both["f"]).index]
    out["dates"] = [x.date().isoformat() for x in both.index]
    out["fund"] = both["f"].round(5).tolist()
    out["bench"] = [None if pd.isna(v) else round(float(v), 5) for v in both["b"]]
    return out


@app.get("/rolling")
def rolling_all(window_years: int = Query(3, ge=1, le=5)):
    df = query_df("""SELECT r.scheme_code, s.scheme_name, s.category, r.as_of, r.observations, r.first_end_date,
                            r.min_return, r.median_return, r.max_return, r.pct_positive, r.pct_beat_benchmark
                     FROM fund_rolling r JOIN schemes s USING (scheme_code) WHERE r.window_years = %s""",
                  (window_years,))
    return [{**r, "as_of": str(r["as_of"]), "first_end_date": str(r["first_end_date"])} for r in _records(df)]


@app.get("/funds/{scheme_code}/sip")
def sip(scheme_code: int, amount: float = Query(5000, gt=0, le=10_000_000),
        start: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"), end: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
        day: int = Query(1, ge=1, le=28)):
    res, bench_name = sip_for_scheme(scheme_code, amount, start, end, day)
    d = res.to_dict()
    schedule = d.pop("schedule") or []
    return {"scheme_code": scheme_code, "benchmark": bench_name, "raw": d, "display": display_row(d),
            "schedule": [{**x, "nav": round(x["nav"], 4), "units": round(x["units"], 4), "value": round(x["value"], 2),
                          "benchmark_value": None if x["benchmark_value"] is None else round(x["benchmark_value"], 2)}
                         for x in schedule]}


# ---------------------------------------------------------------- holdings and overlap
def _position(p) -> dict:
    return {"isin": p.isin, "instrument": p.instrument, "industry": p.industry, "weight": round(p.weight, 4)}


@app.get("/holdings/coverage")
def holdings_coverage():
    rows = holdings_mod.coverage()
    return [{**r, "as_of": str(r["as_of"]) if r["as_of"] else None} for r in rows]


@app.get("/funds/{scheme_code}/holdings")
def fund_holdings(scheme_code: int):
    d = holdings_mod.holdings([scheme_code]).get(scheme_code)
    if not d:
        raise HTTPException(404, "No portfolio disclosure loaded for this fund yet")
    pos = list(d["positions"].values())
    sectors: dict[str, float] = {}
    for p in pos:
        sectors[p.industry or "Other"] = sectors.get(p.industry or "Other", 0.0) + p.weight
    return {"scheme_code": scheme_code, "as_of": str(d["as_of"]), "source_url": d["source_url"],
            "count": len(pos), "total_weight": round(sum(p.weight for p in pos), 2),
            "top10_weight": round(sum(p.weight for p in pos[:10]), 2),
            "sectors": [{"industry": k, "weight": round(v, 2)} for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])],
            "positions": [_position(p) for p in pos]}


@app.get("/overlap")
def overlap_endpoint(codes: str = Query(..., pattern=r"^\d+(,\d+){1,4}$")):
    ids = list(dict.fromkeys(int(c) for c in codes.split(",")))
    data = holdings_mod.holdings(ids)
    missing = [c for c in ids if c not in data]
    pairs = []
    for a, b, ov in holdings_mod.pairwise(ids):
        pairs.append({"a": a, "b": b, **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in ov.items() if k != "common"},
                      "common": [{**c, "weight_a": round(c["weight_a"], 4), "weight_b": round(c["weight_b"], 4),
                                  "overlap": round(c["overlap"], 4)} for c in ov["common"]]})
    return {"codes": ids, "missing": missing,
            "as_of": {str(c): str(data[c]["as_of"]) for c in data}, "sources": {str(c): data[c]["source_url"] for c in data},
            "counts": {str(c): len(data[c]["positions"]) for c in data}, "pairs": pairs}
