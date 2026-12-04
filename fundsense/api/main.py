"""FastAPI backend for FundSense."""
from __future__ import annotations

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from fundsense.agent.graph import answer
from fundsense.db import query_df
from fundsense.metrics.service import compute_for_scheme, load_benchmark, load_nav
from fundsense.tools.formatting import display_row

app = FastAPI(title="FundSense API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@app.get("/health")
def health():
    try:
        df = query_df("SELECT (SELECT count(*) FROM schemes) AS schemes, (SELECT max(nav_date) FROM nav_history) AS nav_as_of, "
                      "(SELECT count(*) FROM documents) AS documents")
        return {"status": "ok", **{k: (str(v) if v is not None else None) for k, v in df.iloc[0].items()}}
    except Exception as e:
        return {"status": "degraded", "error": str(e)[:200]}


@app.post("/ask")
def ask(req: AskRequest):
    return answer(req.question)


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
    return {**row, "metrics": metrics, "documents": docs_list}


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
