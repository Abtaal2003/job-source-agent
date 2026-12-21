"""CLI: python -m jobsource <linkedin-job-url> [--json]"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging

from .runtime import agent_session

ICON = {True: "OK ", False: "XX ", None: " - "}


async def _main(url: str, as_json: bool) -> int:
    def show(ev: dict) -> None:
        if not as_json:
            print(f"[{ev['t']:6.1f}s] {ICON[ev['ok']]}{ev['stage']:<9} {ev['message']}")

    async with agent_session() as agent:
        res = await agent.run(url, on_step=show)
    if as_json:
        print(json.dumps(res.to_dict(), indent=2))
    else:
        print()
        print(f"Company      : {res.company_name}  ({res.company_website or 'website not found'})")
        print(f"Job list page: {res.job_list_url or '-'}")
        if res.ats_board:
            print(f"Job board    : {res.ats_board}  (the same jobs, on the company's ATS)")
        print(f"Status       : {res.status}  via {res.method or '-'}"
              + (f"  [{res.ats}, {res.job_count} jobs]" if res.ats else ""))
        print(f"Time         : {res.elapsed_s}s")
    return 0 if res.status == "success" else 1


def main() -> None:
    ap = argparse.ArgumentParser(description="Find a company's job list page from a LinkedIn job URL")
    ap.add_argument("url")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING)
    raise SystemExit(asyncio.run(_main(a.url, a.json)))


if __name__ == "__main__":
    main()
