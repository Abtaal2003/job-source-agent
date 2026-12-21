"""Minimal LLM client: Anthropic Messages API or any OpenAI-compatible Chat Completions API.

Plain httpx calls, no SDKs, so swapping providers (OpenAI, Gemini's OpenAI endpoint, Groq,
OpenRouter, a local server) is just LLM_PROVIDER=openai + LLM_BASE_URL + LLM_API_KEY.
"""
from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from .config import Settings, settings as default_settings


class LLM(Protocol):
    async def json(self, system: str, user: str) -> dict[str, Any]: ...


def parse_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {}
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            v = json.loads(m.group(0))
            return v if isinstance(v, dict) else {}
        except Exception:
            return {}
    return {}


class HttpLLM:
    def __init__(self, cfg: Settings | None = None) -> None:
        self.cfg = cfg or default_settings
        self.provider = self.cfg.resolved_llm_provider
        self.model = self.cfg.resolved_llm_model
        self.client = httpx.AsyncClient(timeout=60)
        self.calls = 0

    async def json(self, system: str, user: str) -> dict[str, Any]:
        self.calls += 1
        if self.provider == "anthropic":
            r = await self.client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": self.cfg.anthropic_api_key or "", "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": self.model, "max_tokens": 400, "temperature": 0, "system": system,
                      "messages": [{"role": "user", "content": user}]},
            )
            r.raise_for_status()
            data = r.json()
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            return parse_json_object(text)
        if self.provider == "openai":
            r = await self.client.post(
                self.cfg.llm_base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {self.cfg.openai_api_key or ''}"},
                json={"model": self.model, "temperature": 0, "max_tokens": 400,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            )
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"] or ""
            return parse_json_object(text)
        raise RuntimeError("No LLM provider configured")

    async def close(self) -> None:
        await self.client.aclose()


def make_llm(cfg: Settings | None = None) -> HttpLLM | None:
    cfg = cfg or default_settings
    return HttpLLM(cfg) if cfg.resolved_llm_provider else None
