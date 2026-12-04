"""FastAPI backend for FundSense."""
from __future__ import annotations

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


@app.get("/funds/{scheme_code}/nav")
def nav(scheme_code: int, years: int = Query(5, ge=1, le=10)):
    s = load_nav(scheme_code)
    if s.empty:
        raise HTTPException(404, "no NAV data for this scheme")
    s = s[s.index >= s.index[-1] - __import__("pandas").DateOffset(years=years)]
    return {"scheme_code": scheme_code, "dates": [d.date().isoformat() for d in s.index], "nav": s.round(4).tolist()}


@app.get("/benchmarks/{index_name}")
def benchmark(index_name: str, years: int = Query(5, ge=1, le=10)):
    s = load_benchmark(index_name)
    if s.empty:
        raise HTTPException(404, "no data for this index")
    s = s[s.index >= s.index[-1] - __import__("pandas").DateOffset(years=years)]
    return {"index_name": index_name, "dates": [d.date().isoformat() for d in s.index], "value": s.round(2).tolist()}


@app.get("/funds/{scheme_code}/metrics")
def metrics(scheme_code: int, years: int = Query(3, ge=1, le=10), benchmark: str | None = None):
    m = compute_for_scheme(scheme_code, years, benchmark).to_dict()
    return {"raw": m, "display": display_row(m)}


@app.get("/scatter")
def scatter(period_years: int = 3, category: str | None = None):
    sql = """SELECT s.scheme_code, s.scheme_name, s.category, m.cagr, m.volatility, m.max_drawdown, m.sharpe
             FROM fund_metrics m JOIN schemes s USING (scheme_code) WHERE m.period_years = %s"""
    params: list = [period_years]
    if category:
        sql += " AND s.category = %s"
        params.append(category)
    df = query_df(sql, params)
    return df.astype(object).where(df.notna(), None).to_dict("records")
