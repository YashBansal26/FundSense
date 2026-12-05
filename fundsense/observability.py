"""Cost, latency and tracing for every /ask call.

* Every answer is logged to the ``ask_log`` table (latency, tokens, estimated cost, validation result).
  The public stats page reads it back in aggregate; question text is never published.
* If LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, each answer is also sent to Langfuse as a trace,
  with one generation per LLM call, over its OpenTelemetry (OTLP/HTTP JSON) endpoint. Without keys nothing
  is sent anywhere. LANGFUSE_HOST defaults to Langfuse Cloud (EU); use https://us.cloud.langfuse.com for US.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import threading

import httpx

from fundsense.config import get_settings
from fundsense.db import connect


def _env(name: str, default: str = "") -> str:
    """Environment first (tests, hosting dashboards), then .env through the settings object."""
    return os.environ.get(name) or getattr(get_settings(), name.lower(), "") or default

log = logging.getLogger(__name__)

# USD per million tokens (input, output), list prices. Free-tier calls cost nothing, so these are what the
# same traffic would cost on a paid plan. Override or extend with LLM_PRICES='{"model": [in, out]}'.
PRICES: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),     # Google AI pricing as cited in Oct 2026
    "openai/gpt-oss-120b": (0.15, 0.60),       # Groq published rate, Aug to Oct 2026
    "qwen/qwen3.8-27b": (0.80, 4.00),          # Groq preview rate, Oct 2026
}


def prices() -> dict[str, tuple[float, float]]:
    p = dict(PRICES)
    try:
        p.update({k: (float(v[0]), float(v[1])) for k, v in json.loads(_env("LLM_PRICES", "{}")).items()})
    except (ValueError, TypeError, IndexError):
        log.warning("LLM_PRICES is not valid JSON; using built-in prices")
    return p


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    pr = prices().get(model)
    if not pr:
        return None
    return (input_tokens * pr[0] + output_tokens * pr[1]) / 1_000_000


# ---------------------------------------------------------------- ask_log
def log_ask(result: dict) -> None:
    llm = result.get("llm") or {}
    v = result.get("validation") or {}
    try:
        with connect() as conn:
            conn.execute(
                """INSERT INTO ask_log (question, language, intents, provider, model, llm_calls, input_tokens,
                       output_tokens, cost_usd, latency_s, validation_ok, refusal_type, errors, trace_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (result.get("question", "")[:1000], result.get("language"),
                 ",".join((result.get("plan") or {}).get("intents") or []), llm.get("provider"), llm.get("model"),
                 llm.get("calls"), llm.get("input_tokens"), llm.get("output_tokens"), result.get("cost_usd"),
                 result.get("latency_s"), v.get("ok") if v else None, result.get("refusal_type"),
                 len(result.get("errors") or []), result.get("trace_id")),
            )
            conn.commit()
    except Exception as e:  # observability must never break an answer
        log.warning("ask_log insert failed: %s", e)


def stats(days: int = 30) -> dict:
    from fundsense.db import query_df
    df = query_df(
        """SELECT count(*) AS answers,
                  percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_s) AS latency_p50_s,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_s) AS latency_p95_s,
                  avg(input_tokens + output_tokens) AS avg_tokens,
                  avg(cost_usd) AS avg_cost_usd, sum(cost_usd) AS total_cost_usd,
                  avg(llm_calls) AS avg_llm_calls,
                  avg(CASE WHEN validation_ok THEN 1.0 WHEN validation_ok IS NOT NULL THEN 0.0 END) AS validation_pass_rate,
                  count(*) FILTER (WHERE refusal_type IS NOT NULL) AS refusals,
                  min(asked_at) AS since
           FROM ask_log WHERE asked_at > now() - make_interval(days => %s)""", (days,))
    row = {k: (None if v is None or v != v else (float(v) if not isinstance(v, (str, int)) and hasattr(v, "__float__") else v))
           for k, v in df.iloc[0].items()}
    row["since"] = str(df.iloc[0]["since"]) if df.iloc[0]["since"] is not None else None
    daily = query_df(
        """SELECT date_trunc('day', asked_at)::date AS day, count(*) AS answers,
                  percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_s) AS latency_p50_s, sum(cost_usd) AS cost_usd
           FROM ask_log WHERE asked_at > now() - make_interval(days => %s) GROUP BY 1 ORDER BY 1""", (days,))
    mix = query_df("""SELECT coalesce(language, 'en') AS language, count(*) AS n FROM ask_log
                      WHERE asked_at > now() - make_interval(days => %s) GROUP BY 1 ORDER BY 2 DESC""", (days,))
    models = query_df("""SELECT provider, model, count(*) AS n FROM ask_log
                         WHERE asked_at > now() - make_interval(days => %s) GROUP BY 1, 2 ORDER BY 3 DESC""", (days,))
    clean = lambda d: [{k: (str(v) if k == "day" else (None if v is None or v != v else v)) for k, v in r.items()}
                       for r in d.to_dict("records")]
    return {"days": days, **row, "daily": clean(daily), "languages": clean(mix), "models": clean(models),
            "prices_usd_per_million": {k: list(v) for k, v in prices().items()},
            "tracing": "langfuse" if langfuse_enabled() else "off"}


# ---------------------------------------------------------------- Langfuse (OTLP/HTTP JSON)
def langfuse_enabled() -> bool:
    return bool(_env("LANGFUSE_PUBLIC_KEY") and _env("LANGFUSE_SECRET_KEY"))


def new_trace_id() -> str:
    return secrets.token_hex(16)


def _attr(key: str, value) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if not isinstance(value, str):
        value = json.dumps(value, default=str, ensure_ascii=False)
    return {"key": key, "value": {"stringValue": value}}


def build_otlp(result: dict, calls: list[dict], trace_id: str, t_start_ns: int, t_end_ns: int) -> dict:
    """One root span for the question and one generation span per LLM call."""
    root_id = secrets.token_hex(8)
    llm = result.get("llm") or {}
    root = {
        "traceId": trace_id, "spanId": root_id, "name": "fundsense.ask", "kind": 1,
        "startTimeUnixNano": str(t_start_ns), "endTimeUnixNano": str(t_end_ns),
        "attributes": [
            _attr("langfuse.trace.name", "ask"),
            _attr("langfuse.trace.input", result.get("question", "")),
            _attr("langfuse.trace.output", result.get("answer") or ""),
            _attr("langfuse.trace.metadata.language", result.get("language") or "en"),
            _attr("langfuse.trace.metadata.validation_ok", bool((result.get("validation") or {}).get("ok"))),
            _attr("langfuse.trace.metadata.refusal_type", result.get("refusal_type") or ""),
            _attr("langfuse.trace.metadata.trace", result.get("trace") or []),
            _attr("langfuse.observation.type", "span"),
            _attr("gen_ai.system", llm.get("provider") or ""),
        ],
    }
    spans = [root]
    for c in calls:
        spans.append({
            "traceId": trace_id, "spanId": secrets.token_hex(8), "parentSpanId": root_id,
            "name": c.get("name", "llm"), "kind": 3,
            "startTimeUnixNano": str(c["start_ns"]), "endTimeUnixNano": str(c["end_ns"]),
            "attributes": [
                _attr("langfuse.observation.type", "generation"),
                _attr("langfuse.observation.input", [{"role": "system", "content": c["system"]},
                                                     {"role": "user", "content": c["user"]}]),
                _attr("langfuse.observation.output", c.get("output") or ""),
                _attr("gen_ai.system", c.get("provider") or ""),
                _attr("gen_ai.request.model", c.get("model") or ""),
                _attr("langfuse.observation.model.name", c.get("model") or ""),
                _attr("gen_ai.response.model", c.get("model") or ""),
                _attr("gen_ai.usage.input_tokens", int(c.get("input_tokens") or 0)),
                _attr("gen_ai.usage.output_tokens", int(c.get("output_tokens") or 0)),
            ],
        })
    return {"resourceSpans": [{
        "resource": {"attributes": [_attr("service.name", "fundsense")]},
        "scopeSpans": [{"scope": {"name": "fundsense.agent"}, "spans": spans}],
    }]}


def send_trace(payload: dict) -> None:
    if not langfuse_enabled():
        return
    host = _env("LANGFUSE_HOST", "https://cloud.langfuse.com").rstrip("/")
    auth = base64.b64encode(f"{_env('LANGFUSE_PUBLIC_KEY')}:{_env('LANGFUSE_SECRET_KEY')}".encode()).decode()

    def post():
        try:
            r = httpx.post(f"{host}/api/public/otel/v1/traces", json=payload, timeout=15,
                           headers={"Authorization": f"Basic {auth}"})
            if r.status_code >= 300:
                log.warning("Langfuse rejected trace: %s %s", r.status_code, r.text[:200])
        except Exception as e:
            log.warning("Langfuse trace failed: %s", e)

    threading.Thread(target=post, daemon=True).start()
