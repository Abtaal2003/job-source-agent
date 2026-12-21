"""Step-by-step trace of what the agent did. Shown live in the web UI and saved in eval reports."""
from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable

StepCallback = Callable[[dict], Awaitable[None] | None]


@dataclass
class Step:
    stage: str      # linkedin | website | careers | agent | verify | fallback
    message: str
    url: str = ""
    ok: bool | None = None
    t: float = 0.0  # seconds since start


@dataclass
class Tracer:
    callback: StepCallback | None = None
    steps: list[Step] = field(default_factory=list)
    t0: float = field(default_factory=time.monotonic)

    async def log(self, stage: str, message: str, url: str = "", ok: bool | None = None) -> None:
        step = Step(stage, message, url, ok, round(time.monotonic() - self.t0, 2))
        self.steps.append(step)
        if self.callback:
            res = self.callback({"type": "step", **asdict(step)})
            if asyncio.iscoroutine(res):
                await res

    def as_list(self) -> list[dict[str, Any]]:
        return [asdict(s) for s in self.steps]
