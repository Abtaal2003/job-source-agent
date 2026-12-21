"""Web app: paste LinkedIn job URLs, watch the agent work step by step, get the job list pages.

    uvicorn app.main:app --port 8000
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from jobsource import JobSourceAgent
from jobsource.config import settings
from jobsource.fetch import HttpWeb
from jobsource.llm import make_llm

STATIC = Path(__file__).parent / "static"
MAX_PARALLEL_RUNS = 4

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    web = HttpWeb(settings)
    llm = make_llm(settings)
    state["agent"] = JobSourceAgent(web, llm, settings)
    state["sem"] = asyncio.Semaphore(MAX_PARALLEL_RUNS)
    yield
    await web.close()
    if llm:
        await llm.close()


app = FastAPI(title="LinkedIn Job Source Agent", lifespan=lifespan)


def _agent() -> JobSourceAgent:
    return state["agent"]


def _fresh_cache() -> None:
    # Keep results fresh between requests, but share the browser and connections.
    web = _agent().web
    if hasattr(web, "cache") and len(web.cache) > 500:
        web.cache.clear()


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "llm": settings.resolved_llm_provider or None, "browser": settings.browser_mode}


@app.get("/api/resolve")
async def resolve(url: str = Query(..., description="LinkedIn job URL")) -> dict:
    if "linkedin.com" not in url and not url.strip().isdigit():
        raise HTTPException(400, "Expected a LinkedIn job URL")
    _fresh_cache()
    async with state["sem"]:
        res = await _agent().run(url)
    return res.to_dict()


@app.get("/api/stream")
async def stream(url: str = Query(...)) -> StreamingResponse:
    """Server-Sent Events: one `step` event per agent step, then a `result` event."""
    q: asyncio.Queue = asyncio.Queue()

    async def on_step(ev: dict) -> None:
        await q.put(ev)

    async def worker() -> None:
        try:
            _fresh_cache()
            async with state["sem"]:
                res = await _agent().run(url, on_step=on_step)
            await q.put({"type": "result", **res.to_dict()})
        except Exception as e:  # pragma: no cover
            await q.put({"type": "result", "status": "failed", "note": str(e), "input_url": url})
        finally:
            await q.put(None)

    async def events():
        task = asyncio.create_task(worker())
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if ev is None:
                    break
                yield f"event: {ev['type']}\ndata: {json.dumps(ev)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class BatchIn(BaseModel):
    urls: list[str]


@app.post("/api/batch")
async def batch(body: BatchIn) -> dict:
    urls = [u.strip() for u in body.urls if u.strip()][:30]
    results = await asyncio.gather(*(resolve(u) for u in urls), return_exceptions=True)
    out = [r if isinstance(r, dict) else {"input_url": u, "status": "failed", "note": str(r)}
           for u, r in zip(urls, results)]
    ok = sum(r.get("status") == "success" for r in out)
    return {"success": ok, "total": len(out), "success_rate": round(ok / len(out), 3) if out else 0,
            "results": out}
