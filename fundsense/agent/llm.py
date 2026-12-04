"""Minimal hosted-LLM client (Gemini or Groq, both have free tiers).

The LLM is used for three things only: classifying intent / planning,
writing SQL for screening, and wording the final answer from tool outputs.
"""
from __future__ import annotations

import json
import re
import time

import httpx

from fundsense.config import get_settings


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, provider: str | None = None):
        self.s = get_settings()
        self.provider = (provider or self.s.llm_provider).lower()
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.records: list[dict] = []   # one entry per call, for tracing

    @property
    def model(self) -> str:
        return self.s.gemini_model if self.provider == "gemini" else self.s.groq_model

    def available(self) -> bool:
        return bool(self.s.gemini_api_key if self.provider == "gemini" else self.s.groq_api_key)

    def complete(self, system: str, user: str, temperature: float = 0.0, json_mode: bool = False) -> str:
        if not self.available():
            raise LLMError(f"No API key configured for LLM provider '{self.provider}'")
        for attempt in range(3):
            try:
                t0, in0, out0 = time.time_ns(), self.input_tokens, self.output_tokens
                text = self._gemini(system, user, temperature, json_mode) if self.provider == "gemini" \
                    else self._groq(system, user, temperature, json_mode)
                self.calls += 1
                self.records.append({"start_ns": t0, "end_ns": time.time_ns(), "provider": self.provider,
                                     "model": self.model, "system": system, "user": user, "output": text,
                                     "input_tokens": self.input_tokens - in0, "output_tokens": self.output_tokens - out0,
                                     "name": "llm.json" if json_mode else "llm.text"})
                return text
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 500, 503) and attempt < 2:
                    time.sleep(2 * (attempt + 1) ** 2)
                    continue
                raise LLMError(f"{self.provider} error {e.response.status_code}: {e.response.text[:300]}") from e
        raise LLMError("LLM call failed")

    def complete_json(self, system: str, user: str) -> dict:
        text = self.complete(system, user, json_mode=True)
        return parse_json(text)

    def _gemini(self, system, user, temperature, json_mode) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_model}:generateContent"
        cfg = {"temperature": temperature}
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": cfg}
        r = httpx.post(url, json=body, headers={"x-goog-api-key": self.s.gemini_api_key}, timeout=90)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usageMetadata", {})
        self.input_tokens += usage.get("promptTokenCount", 0)
        self.output_tokens += usage.get("candidatesTokenCount", 0)
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected Gemini response: {str(data)[:300]}") from e

    def _groq(self, system, user, temperature, json_mode) -> str:
        body = {"model": self.s.groq_model, "temperature": temperature,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", json=body,
                       headers={"Authorization": f"Bearer {self.s.groq_api_key}"}, timeout=90)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        self.input_tokens += usage.get("prompt_tokens", 0)
        self.output_tokens += usage.get("completion_tokens", 0)
        return data["choices"][0]["message"]["content"]


def parse_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"LLM did not return JSON: {text[:200]}")
    return json.loads(text[start:end + 1])


def extract_sql(text: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    sql = m.group(1) if m else text
    return sql.strip().rstrip(";").strip()
