"""Streamlit front end: ask questions, compare funds, explore risk vs return."""
from __future__ import annotations

import os

import httpx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

API = os.environ.get("API_URL", "http://localhost:8000")
st.set_page_config(page_title="FundSense", page_icon="📈", layout="wide")


def api_get(path, **params):
    r = httpx.get(f"{API}{path}", params=params, timeout=60)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=3600)
def all_funds():
    return pd.DataFrame(api_get("/funds"))


st.title("FundSense")
st.caption("Answers from AMFI NAV/TER data, Nifty TRI benchmarks and official SID/KIM documents. "
           "Numbers are computed in code, never by the language model. Not investment advice.")

try:
    h = api_get("/health")
    st.sidebar.write(f"**Data:** {h.get('schemes')} schemes · NAV as of {h.get('nav_as_of')} · {h.get('documents')} documents")
    if h.get("last_refresh"):
        st.sidebar.caption(f"Last refreshed {pd.Timestamp(h['last_refresh']).tz_convert('Asia/Kolkata'):%d %b %Y, %H:%M} IST")
    if h.get("refreshing"):
        st.sidebar.info("Fetching the latest NAVs from AMFI in the background; reload in a few minutes.")
except Exception as e:
    st.sidebar.error(f"API unavailable: {e}")

tab_ask, tab_compare, tab_scatter = st.tabs(["Ask", "Compare funds", "Risk vs return"])

with tab_ask:
    examples = [
        "Which flexi cap funds beat the Nifty 500 over 3 years with a smaller max drawdown than Parag Parikh Flexi Cap, and what are their exit loads?",
        "Large cap funds with expense ratio under 1%",
        "Compare the 5-year Sharpe and Sortino of HDFC Mid Cap and Kotak Emerging Equity",
        "What is the investment strategy of Parag Parikh Flexi Cap Fund?",
    ]
    q = st.text_area("Your question", value=st.session_state.get("q", ""), height=80)
    cols = st.columns(len(examples))
    for c, ex in zip(cols, examples):
        if c.button(ex[:40] + "…", help=ex):
            st.session_state["q"] = ex
            st.rerun()
    if st.button("Ask", type="primary") and q.strip():
        with st.spinner("Planning, querying and calculating…"):
            try:
                r = httpx.post(f"{API}/ask", json={"question": q}, timeout=180).json()
            except Exception as e:
                st.error(f"Request failed: {e}")
                st.stop()
        st.markdown(r["answer"])
        if r.get("citations"):
            st.subheader("Sources")
            for c in r["citations"]:
                st.markdown(f"[{c['ref']}] [{c['citation']}]({c['source_url']}#page={c['page']})")
        for o in r.get("tool_outputs", []):
            if o["tool"] in ("filter_funds", "get_metrics") and o.get("rows"):
                df = pd.DataFrame(o["rows"])
                with st.expander(f"{o['tool']} output ({len(df)} rows)"):
                    if o.get("sql"):
                        st.code(o["sql"], language="sql")
                    st.dataframe(df, use_container_width=True)
        v = r.get("validation") or {}
        st.caption(f"Number check: {'passed' if v.get('ok') else 'n/a' if not v else 'failed → tool-only answer'} · "
                   f"{r['latency_s']}s · LLM calls: {r['llm']['calls']} · trace: {' → '.join(r.get('trace') or [])}")

with tab_compare:
    funds = all_funds()
    if funds.empty:
        st.info("No funds loaded yet. Run the ingestion pipeline.")
    else:
        names = st.multiselect("Funds", funds["scheme_name"].tolist(), max_selections=5)
        years = st.radio("Period", [1, 3, 5], index=1, horizontal=True)
        if names:
            sel = funds[funds["scheme_name"].isin(names)]
            rows, fig = [], go.Figure()
            for f in sel.itertuples():
                m = api_get(f"/funds/{f.scheme_code}/metrics", years=years)["display"]
                rows.append({"Fund": f.scheme_name, "TER": f"{f.ter:.2f}%" if f.ter is not None else "n/a",
                             **{k: m[k] for k in ["cagr", "benchmark_cagr", "outperformance", "volatility",
                                                  "sharpe", "sortino", "max_drawdown", "alpha", "beta",
                                                  "tracking_error"]}})
                nav = api_get(f"/funds/{f.scheme_code}/nav", years=years)
                s = pd.Series(nav["nav"], index=pd.to_datetime(nav["dates"]))
                fig.add_trace(go.Scatter(x=s.index, y=s / s.iloc[0] * 100, name=f.scheme_name, mode="lines"))
            st.dataframe(pd.DataFrame(rows).set_index("Fund"), use_container_width=True)
            fig.update_layout(title="Growth of 100 (NAV rebased)", yaxis_title="Value", hovermode="x unified")
            st.plotly_chart(fig, use_container_width=True)

with tab_scatter:
    years = st.radio("Period ", [1, 3, 5], index=1, horizontal=True, key="sc_years")
    cats = ["All"] + sorted(all_funds()["category"].dropna().unique().tolist()) if not all_funds().empty else ["All"]
    cat = st.selectbox("Category", cats)
    data = pd.DataFrame(api_get("/scatter", period_years=years, **({} if cat == "All" else {"category": cat})))
    if data.empty:
        st.info("No metrics computed yet.")
    else:
        data["CAGR %"] = data["cagr"] * 100
        data["Volatility %"] = data["volatility"] * 100
        fig = px.scatter(data, x="Volatility %", y="CAGR %", color="category", hover_name="scheme_name",
                         hover_data={"sharpe": ":.2f"}, title=f"Risk vs return, {years}-year")
        st.plotly_chart(fig, use_container_width=True)
