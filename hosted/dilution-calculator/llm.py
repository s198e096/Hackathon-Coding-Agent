"""Minimal client for Fetch.ai's ASI:One LLM API (OpenAI-compatible chat completions).

Docs: https://docs.asi1.ai  ·  Key: https://asi1.ai/dashboard/api-keys  ->  ASI_ONE_API_KEY
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Optional

DEFAULT_BASE = "https://api.asi1.ai/v1"


def _url() -> str:
    # Agentverse-hosted agents get ASI1_BASE_URL and ASI1_API_KEY injected automatically.
    return os.environ.get("ASI1_BASE_URL", DEFAULT_BASE).rstrip("/") + "/chat/completions"

# $ per million tokens (input, output), from docs.asi1.ai/documentation/models
PRICING = {"asi1-mini": (0.18, 0.45), "asi1": (0.50, 1.90), "asi1-ultra": (1.26, 3.96)}


class LLMError(RuntimeError):
    pass


class AuthError(LLMError):
    pass


def api_key() -> Optional[str]:
    return os.environ.get("ASI_ONE_API_KEY") or os.environ.get("ASI1_API_KEY")


def chat(messages: list[dict], model: str = "asi1", schema: Optional[dict] = None,
         schema_name: str = "result", max_tokens: int = 8000, temperature: float = 0.2,
         timeout: int = 180) -> tuple[object, float]:
    """Send a chat completion. Returns (text, or parsed JSON when schema is given; cost USD)."""
    key = api_key()
    if not key:
        raise AuthError("ASI_ONE_API_KEY is not set")
    body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens,
                  "temperature": temperature}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": schema_name, "strict": True, "schema": schema}}
    data = json.dumps(body).encode()
    req = urllib.request.Request(_url(), data=data, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}"})

    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="ignore")[:400]
            if e.code in (401, 403):
                raise AuthError(f"ASI:One rejected the API key ({e.code}): {detail}")
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise LLMError(f"ASI:One HTTP {e.code}: {detail}")
        except urllib.error.URLError as e:
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise LLMError(f"ASI:One unreachable: {e}")

    choice = resp["choices"][0]
    if choice.get("finish_reason") == "length":
        raise LLMError("ASI:One response was cut off (max_tokens)")
    text = choice["message"].get("content") or ""
    usage = resp.get("usage") or {}
    price = PRICING.get(model)
    cost = 0.0
    if price:
        cost = (usage.get("prompt_tokens", 0) * price[0]
                + usage.get("completion_tokens", 0) * price[1]) / 1e6
    if schema:
        return _parse_json(text), round(cost, 5)
    return text.strip(), round(cost, 5)


def _parse_json(text: str):
    t = text.strip()
    if t.startswith("```"):  # tolerate a fenced reply
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start >= 0 and end > start:
            return json.loads(t[start:end + 1])
        raise LLMError(f"ASI:One did not return JSON: {text[:200]}")
