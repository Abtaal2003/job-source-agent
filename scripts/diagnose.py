"""Shows what each outside service returns on *your* connection, step by step.

    uv run python scripts/diagnose.py https://www.linkedin.com/jobs/view/4503677114/
    uv run python scripts/diagnose.py <url> --dump     # also saves the search engines' HTML to results/

Paste the output back if something fails: it says which step is blocked and how.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobsource.config import settings  # noqa: E402
from jobsource.fetch import HttpWeb  # noqa: E402
from jobsource.linkedin import (_is_blocked, company_page_url, parse_company_website,  # noqa: E402
                                parse_job_id, parse_job_page)
from jobsource.website import (SEARCH_ENGINES, domain_candidates, result_urls,  # noqa: E402
                               verify_site)


def line(label: str, page, extra: str = "") -> None:
    state = "BLOCKED" if _is_blocked(page) or page.looks_blocked else ("ok" if page.ok else "fail")
    print(f"  {label:<34} HTTP {page.status:<4} {state:<8} {page.title[:50]!r} {extra}")
    if page.error:
        print(f"  {'':<34} error: {page.error[:150]}")


async def main(url: str) -> None:
    web = HttpWeb(settings)
    try:
        jid = parse_job_id(url)
        print(f"\n1. LinkedIn job {jid}")
        job = None
        for u in (f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{jid}",
                  f"https://www.linkedin.com/jobs/view/{jid}/"):
            p = await web.get(u, render=False)
            j = parse_job_page(p, jid) if p.ok else None
            line(u.split("linkedin.com")[1][:34], p, f"company={j.company_name!r}" if j else "")
            if j and j.company_name and not job:
                job = j
        if not job:
            print("  -> cannot read the job page; stopping")
            return
        print(f"  company={job.company_name!r} linkedin={job.company_linkedin_url} apply={job.apply_url or '-'}")

        print("\n2. LinkedIn company page")
        cu = company_page_url(job.company_linkedin_url) if job.company_linkedin_url else ""
        if cu:
            for label, u, render in (("www (http)", cu, False),
                                     ("country page (http)", job.company_linkedin_url.rstrip("/") + "/", False),
                                     ("www (headless browser)", cu, True)):
                p = await web.get(u, render=render)
                site = parse_company_website(p) if p.ok and not _is_blocked(p) else ""
                line(label, p, f"website={site or '-'}")

        print("\n3. Search engines")
        q = quote_plus(f"{job.company_name} official website")
        for engine, tmpl in SEARCH_ENGINES:
            for render in (False, True):
                p = await web.get(tmpl.format(q=q), render=render)
                res = result_urls(p, engine) if p.ok else []
                line(f"{engine} ({'browser' if render else 'http'})", p, f"{len(res)} results: {res[:3]}")
                if DUMP:
                    f = Path("results") / f"diag_{engine}_{'browser' if render else 'http'}.html"
                    f.parent.mkdir(exist_ok=True)
                    f.write_text(p.html, encoding="utf-8")
                    print(f"  {'':<34} saved {f}")

        print("\n4. Likely domains")
        for u in domain_candidates(job.company_name, job.company_linkedin_url)[:8]:
            ok = await verify_site(web, u, job.company_name)
            print(f"  {u:<40} {'MATCH' if ok else '-'}")

        print("\n5. Headless browser")
        b = web.browser
        print(f"  mode={settings.browser_mode} available={None if b is None else b.available}"
              "  (None = not started yet; False = run: uv run playwright install chromium)")
    finally:
        await web.close()


DUMP = "--dump" in sys.argv  # also save each search engine's HTML under results/ (to send for debugging)

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    asyncio.run(main(args[0] if args else "https://www.linkedin.com/jobs/view/4503677114/"))
