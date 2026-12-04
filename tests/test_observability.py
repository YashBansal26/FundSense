"""Cost estimates and the Langfuse trace payload (built locally; nothing is sent in tests)."""
import json

import pytest

from fundsense import observability as obs


def test_cost_from_list_prices():
    assert obs.cost_usd("openai/gpt-oss-120b", 1_000_000, 0) == pytest.approx(0.15)
    assert obs.cost_usd("openai/gpt-oss-120b", 2000, 500) == pytest.approx((2000 * 0.15 + 500 * 0.60) / 1e6)
    assert obs.cost_usd("some/unknown-model", 1000, 1000) is None


def test_prices_can_be_overridden(monkeypatch):
    monkeypatch.setenv("LLM_PRICES", json.dumps({"some/unknown-model": [1.0, 2.0]}))
    assert obs.cost_usd("some/unknown-model", 1_000_000, 1_000_000) == pytest.approx(3.0)
    monkeypatch.setenv("LLM_PRICES", "not json")
    assert obs.cost_usd("some/unknown-model", 1, 1) is None


def test_tracing_is_off_without_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    assert not obs.langfuse_enabled()
    obs.send_trace({"resourceSpans": []})   # returns without any network call


def test_otlp_payload_has_root_and_generation_spans():
    result = {"question": "q", "answer": "a", "language": "hi", "validation": {"ok": True},
              "trace": ["precheck:hi"], "llm": {"provider": "groq"}}
    calls = [{"start_ns": 1, "end_ns": 2, "provider": "groq", "model": "m", "system": "s", "user": "u",
              "output": "o", "input_tokens": 10, "output_tokens": 5, "name": "llm.json"}]
    tid = obs.new_trace_id()
    p = obs.build_otlp(result, calls, tid, 0, 3)
    spans = p["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len(tid) == 32 and len(spans) == 2
    root, gen = spans
    assert gen["parentSpanId"] == root["spanId"] and gen["traceId"] == tid
    attrs = {a["key"]: a["value"] for a in gen["attributes"]}
    assert attrs["langfuse.observation.type"] == {"stringValue": "generation"}
    assert attrs["gen_ai.usage.input_tokens"] == {"intValue": "10"}
