"""Batch evaluation: run the agent on a list of LinkedIn job URLs and report the success rate.

    python -m jobsource.eval data/test_urls.txt
    python -m jobsource.eval data/test_urls.txt --concurrency 3 --out results/

Writes results/<timestamp>/results.csv, results.json and report.md.
A URL counts as a success when the agent returns a job list page that it verified
(ATS API/board check, or enough job-ad links on a self-hosted page).
Optional expected answers: a CSV `data/expected.csv` with columns linkedin_url,expected_url;
a result matches when it points at the same ATS board or the same page.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import time
from collections import Counter
from pathlib import Path

from .ats import match_ats
from .pipeline import Result
from .runtime import agent_session


def load_urls(path: str) -> list[str]:
    urls = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.split("#")[0].strip()
        if line:
            urls.append(line)
    return urls


def load_expected(path: str | None) -> dict[str, str]:
    if not path or not Path(path).exists():
        return {}
    with open(path) as f:
        return {r["linkedin_url"].strip(): r["expected_url"].strip() for r in csv.DictReader(f) if r.get("expected_url")}


def same_target(found: str, expected: str) -> bool:
    if not found or not expected:
        return False
    a, b = match_ats(found), match_ats(expected)
    if a and b:
        return a.ats == b.ats and a.slug.lower() == b.slug.lower()
    norm = lambda u: u.split("?")[0].split("#")[0].rstrip("/").replace("://www.", "://").lower()
    return norm(found) == norm(expected)


def matches(r: Result, expected: str) -> bool:
    return same_target(r.job_list_url, expected) or same_target(r.ats_board, expected)


async def run_eval(urls: list[str], concurrency: int, expected: dict[str, str]) -> list[Result]:
    sem = asyncio.Semaphore(concurrency)
    results: list[Result | None] = [None] * len(urls)
    done = 0
    async with agent_session() as agent:
        async def one(i: int, url: str) -> None:
            nonlocal done
            async with sem:
                r = await agent.run(url)
            results[i] = r
            done += 1
            mark = "OK " if r.status == "success" else ("~  " if r.status == "partial" else "XX ")
            exp = expected.get(url)
            match = "" if not exp else ("  [matches expected]" if matches(r, exp) else "  [DIFFERS from expected]")
            print(f"{done:>2}/{len(urls)} {mark} {r.company_name[:28]:<28} {r.job_list_url or r.note[:70]}"
                  f"  ({r.elapsed_s}s){match}", flush=True)

        await asyncio.gather(*(one(i, u) for i, u in enumerate(urls)))
        # LinkedIn rate limits (HTTP 429) are temporary: retry those once, slowly, at the end
        retry = [i for i, r in enumerate(results) if r and r.failed_stage == "linkedin" and "429" in r.note]
        if retry:
            print(f"\nLinkedIn rate-limited {len(retry)} request(s); waiting 30s and retrying them once", flush=True)
            await asyncio.sleep(30)
            for i in retry:
                r = await agent.run(urls[i])
                results[i] = r
                mark = "OK " if r.status == "success" else ("~  " if r.status == "partial" else "XX ")
                print(f"retry {mark} {r.company_name[:28]:<28} {r.job_list_url or r.note[:70]}  ({r.elapsed_s}s)",
                      flush=True)
    return [r for r in results if r is not None]


def write_report(results: list[Result], out_dir: Path, expected: dict[str, str]) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(results)
    ok = sum(r.status == "success" for r in results)
    partial = sum(r.status == "partial" for r in results)
    li_ok = sum(bool(r.company_name) for r in results)
    site_ok = sum(bool(r.company_website) for r in results)
    methods = Counter(r.method for r in results if r.status == "success")
    atss = Counter(r.ats or "self-hosted" for r in results if r.status == "success")
    fails = Counter(r.failed_stage for r in results if r.status != "success")
    confirmed = sum(r.status == "success" and ("LinkedIn job is" in r.note or "including the LinkedIn job" in r.note)
                    for r in results)
    exp_checked = [r for r in results if r.input_url in expected]
    exp_ok = sum(matches(r, expected[r.input_url]) for r in exp_checked)
    summary = {
        "total": n, "success": ok, "success_rate": round(ok / n, 3) if n else 0,
        "partial": partial, "careers_page_reached": ok + partial, "linkedin_job_confirmed": confirmed,
        "linkedin_step_ok": li_ok, "website_step_ok": site_ok,
        "methods": dict(methods), "ats": dict(atss), "failed_stage": dict(fails),
        "avg_seconds": round(sum(r.elapsed_s for r in results) / n, 1) if n else 0,
        "expected_checked": len(exp_checked), "expected_matched": exp_ok,
    }
    fields = ["input_url", "status", "company_name", "company_website", "website_source", "careers_page",
              "job_list_url", "ats_board", "method", "ats", "verified", "job_count", "failed_stage", "note",
              "elapsed_s"]
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields + ["manual_check"])
        w.writeheader()
        for r in results:
            d = r.to_dict()
            w.writerow({k: d.get(k) for k in fields} | {"manual_check": ""})
    (out_dir / "results.json").write_text(json.dumps({"summary": summary, "results": [r.to_dict() for r in results]},
                                                     indent=2), encoding="utf-8")
    lines = [
        "# Job Source Agent: evaluation report", "",
        f"**Success rate: {ok}/{n} = {summary['success_rate']:.0%}** (verified job list page found)", "",
        f"- Careers page reached (brief step 2): {ok + partial}/{n} = {(ok + partial) / n:.0%}" if n else "",
        f"- Successes where the LinkedIn job itself was found on the page or board: {confirmed}/{ok}",
        f"- Partial (careers page found, job list not confirmed): {partial}",
        f"- LinkedIn step (company identified): {li_ok}/{n}",
        f"- Company website found: {site_ok}/{n}",
        f"- Average time per URL: {summary['avg_seconds']}s",
        f"- How successes were found: {dict(methods)}",
        f"- Job boards: {dict(atss)}",
        f"- Where failures stopped: {dict(fails)}",
    ]
    if exp_checked:
        lines.append(f"- Matches known correct answers: {exp_ok}/{len(exp_checked)}")
    lines += ["", "| # | Company | Job list page | Status | Method | Jobs | Time |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(results, 1):
        target = r.job_list_url or r.note.replace("|", "/")[:80]
        jc = "" if r.job_count is None else str(r.job_count)
        lines.append(f"| {i} | {r.company_name or '?'} | {target} | {r.status} | {r.method} | {jc} | {r.elapsed_s}s |")
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls_file")
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--out", default="results")
    ap.add_argument("--expected", default="data/expected.csv")
    a = ap.parse_args()
    urls = load_urls(a.urls_file)
    expected = load_expected(a.expected)
    print(f"Running the agent on {len(urls)} LinkedIn job URLs (concurrency {a.concurrency})\n")
    t0 = time.monotonic()
    results = asyncio.run(run_eval(urls, a.concurrency, expected))
    out_dir = Path(a.out) / time.strftime("%Y%m%d-%H%M%S")
    s = write_report(results, out_dir, expected)
    print(f"\nSuccess rate: {s['success']}/{s['total']} = {s['success_rate']:.0%}   "
          f"(partial: {s['partial']}, total time {time.monotonic() - t0:.0f}s)")
    print(f"Report: {out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
