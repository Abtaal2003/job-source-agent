"""Builds a ready-to-use agent (real web + optional LLM) and cleans it up afterwards."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from .config import Settings, settings as default_settings
from .fetch import HttpWeb
from .llm import make_llm
from .pipeline import JobSourceAgent


@asynccontextmanager
async def agent_session(cfg: Settings | None = None) -> AsyncIterator[JobSourceAgent]:
    cfg = cfg or default_settings
    web = HttpWeb(cfg)
    llm = make_llm(cfg)
    try:
        yield JobSourceAgent(web, llm, cfg)
    finally:
        await web.close()
        if llm is not None:
            await llm.close()
