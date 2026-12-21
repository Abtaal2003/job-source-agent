"""Pick N random LinkedIn job postings (one per company) for the evaluation.

Uses LinkedIn's public job search (no login). Mixes role keywords and locations, then samples
randomly, so the test set covers big and small companies, different countries and site types.

    python scripts/sample_linkedin_urls.py --n 20 --out data/test_urls.txt
    python scripts/sample_linkedin_urls.py --n 20 --seed 7    # a different random set
    python scripts/sample_linkedin_urls.py --company Harvey   # live jobs of one company
"""
from __future__ import annotations

import argparse
import asyncio
import random
import re
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

KEYWORDS = ["software engineer", "data scientist", "product manager", "marketing", "sales", "designer",
            "accountant", "machine learning", "customer success", "nurse", "operations", "devops",
            "recruiter", "analyst", "frontend", "backend", "legal counsel", "hr"]
LOCATIONS = ["United States", "United Kingdom", "Germany", "Finland", "Netherlands", "Canada", "Sweden",
             "Ireland", "France", "Australia", "Singapore", "Remote"]
SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")


def parse_search_page(html: str) -> list[tuple[str, str]]:
    """(job id, company) pairs from a LinkedIn guest search page (same markup JobSpy relies on)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for card in soup.find_all(class_="base-search-card"):
        m = re.search(r"(\d{6,})$", str(card.get("data-entity-urn", "")))
        if not m:
            a = card.find("a", href=re.compile(r"/jobs/view/"))
            m = re.search(r"-(\d{8,})", a["href"]) if a else None
        comp = card.find("h4", class_="base-search-card__subtitle")
        if m and comp:
            out.append((m.group(1), comp.get_text(" ", strip=True)))
    return out


async def search(client: httpx.AsyncClient, kw: str, loc: str, start: int) -> list[tuple[str, str]]:
    r = await client.get(SEARCH, params={"keywords": kw, "location": loc, "start": start})
    if r.status_code != 200:
        print(f"  (LinkedIn answered HTTP {r.status_code}; slowing down)")
        await asyncio.sleep(5)
        return []
    return parse_search_page(r.text)


async def find_company_jobs(company: str) -> None:
    """Prints live LinkedIn job URLs of one company (e.g. to replace a removed example posting)."""
    found: dict[str, str] = {}
    async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                                 timeout=20, follow_redirects=True) as client:
        for loc in ("United States", "United Kingdom", "Worldwide"):
            for job_id, comp in await search(client, company, loc, 0):
                if comp.strip().lower() == company.strip().lower():
                    found.setdefault(job_id, comp)
            if len(found) >= 3:
                break
            await asyncio.sleep(1.5)
    if not found:
        print(f"No live LinkedIn jobs found for {company!r} (try the exact company name as LinkedIn shows it)")
    for job_id, comp in list(found.items())[:5]:
        print(f"https://www.linkedin.com/jobs/view/{job_id}/  # {comp}")


async def main(n: int, seed: int | None, out: str) -> None:
    rnd = random.Random(seed)
    combos = [(k, l) for k in KEYWORDS for l in LOCATIONS]
    rnd.shuffle(combos)
    by_company: dict[str, str] = {}
    async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                                 timeout=20, follow_redirects=True) as client:
        for kw, loc in combos:
            if len(by_company) >= n * 3:
                break
            jobs = await search(client, kw, loc, rnd.choice([0, 0, 25, 50]))
            rnd.shuffle(jobs)
            for job_id, company in jobs[:3]:  # a few per query keeps the mix wide
                by_company.setdefault(company.lower(), job_id)
            print(f"  {kw!r} in {loc}: {len(jobs)} jobs, {len(by_company)} companies so far")
            await asyncio.sleep(1.2 + rnd.random())
    picks = rnd.sample(sorted(by_company.items()), min(n, len(by_company)))
    lines = [f"https://www.linkedin.com/jobs/view/{jid}/  # {comp}" for comp, jid in picks]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {len(lines)} random job URLs to {out}")
    if len(lines) < n:
        print("LinkedIn returned fewer jobs than asked (rate limit?). Wait a minute and run again.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", default="data/test_urls.txt")
    ap.add_argument("--company", help="instead: print live job URLs of this company, e.g. --company Harvey")
    a = ap.parse_args()
    if a.company:
        asyncio.run(find_company_jobs(a.company))
    else:
        asyncio.run(main(a.n, a.seed, a.out))
