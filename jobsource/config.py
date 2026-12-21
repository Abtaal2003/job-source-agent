"""Runtime settings, read from environment variables (and a .env file if present)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # HTTP
    request_timeout: float = float(os.getenv("REQUEST_TIMEOUT", "20"))
    max_body_bytes: int = int(os.getenv("MAX_BODY_BYTES", str(3_000_000)))
    proxy_url: str | None = os.getenv("SCRAPE_PROXY_URL") or None
    linkedin_proxy_url: str | None = os.getenv("LINKEDIN_PROXY_URL") or None
    linkedin_delay_s: float = float(os.getenv("LINKEDIN_DELAY_S", "2.0"))

    # Headless browser: "auto" (only when plain HTTP is blocked/empty), "always", "never"
    browser_mode: str = os.getenv("USE_BROWSER", "auto").lower()
    browser_channel: str | None = os.getenv("BROWSER_CHANNEL") or None  # e.g. "chrome"

    # Crawl budget for the careers finder
    max_pages: int = int(os.getenv("MAX_PAGES", "10"))
    max_depth: int = int(os.getenv("MAX_DEPTH", "3"))
    crawl_seconds: float = float(os.getenv("CRAWL_SECONDS", "40"))

    # LLM web agent (optional). Provider: "anthropic" or "openai" (any OpenAI-compatible API).
    llm_provider: str | None = os.getenv("LLM_PROVIDER") or None
    llm_model: str | None = os.getenv("LLM_MODEL") or None
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY") or None
    agent_max_steps: int = int(os.getenv("AGENT_MAX_STEPS", "5"))

    # Fallbacks
    use_search_fallback: bool = _bool("USE_SEARCH_FALLBACK", True)
    use_ats_probe: bool = _bool("USE_ATS_PROBE", True)

    extra: dict = field(default_factory=dict)

    @property
    def resolved_llm_provider(self) -> str | None:
        if self.llm_provider:
            return self.llm_provider.lower()
        if self.anthropic_api_key:
            return "anthropic"
        if self.openai_api_key:
            return "openai"
        return None

    @property
    def resolved_llm_model(self) -> str | None:
        if self.llm_model:
            return self.llm_model
        p = self.resolved_llm_provider
        if p == "anthropic":
            return "claude-haiku-5-5"
        if p == "openai":
            return "gpt-4o-mini"
        return None


settings = Settings()
