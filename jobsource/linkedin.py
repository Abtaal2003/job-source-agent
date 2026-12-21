"""Step 1: LinkedIn job posting -> company name, company LinkedIn page, company website.

Uses LinkedIn's public (logged-out) pages only:
  * job:     https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<id>  (fallback: /jobs/view/<id>/)
  * company: https://www.linkedin.com/company/<slug>/  ("Website" in the About section)
No login, no cookies. From cloud IPs LinkedIn sometimes answers with an auth wall or HTTP 999;
set LINKEDIN_PROXY_URL to route only LinkedIn requests through a (residential) proxy if so.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit

from .fetch import Page, Web

JOB_ID_RE = re.compile(r"(?:/jobs/view/(?:[^/?#]*?-)?|currentJobId=|jobPosting[:/]|/jobs/view/)(\d{6,})")


@dataclass
class LinkedInJob:
    job_id: str
    title: str = ""
    company_name: str = ""
    company_linkedin_url: str = ""
    apply_url: str = ""          # external "Apply" target, if the job isn't Easy Apply
    blocked: bool = False
    error: str = ""


def parse_job_id(url: str) -> str | None:
    url = url.strip()
    if url.isdigit():
        return url
    m = JOB_ID_RE.search(url)
    if m:
        return m.group(1)
    m = re.search(r"(\d{8,})", url)
    return m.group(1) if m else None


def _unwrap_linkedin_redirect(url: str) -> str:
    """linkedin.com/redir/redirect?url=... and /externalApply/...?url=... -> the real target."""
    try:
        u = urlsplit(url)
    except ValueError:
        return url
    if (u.hostname or "").endswith("linkedin.com"):
        q = parse_qs(u.query)
        if "url" in q and q["url"][0]:
            return unquote(q["url"][0])
    return url


def _json_ld(page: Page) -> list[dict]:
    out = []
    for s in page.soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or s.get_text() or "")
        except Exception:
            continue
        if isinstance(data, list):
            out.extend(d for d in data if isinstance(d, dict))
        elif isinstance(data, dict):
            out.extend(data.get("@graph", [data]) if isinstance(data.get("@graph"), list) else [data])
    return out


def _is_blocked(page: Page) -> bool:
    if page.status in (999, 429, 403) or page.status == 0:
        return True
    fu = (page.final_url or "").lower()
    if "authwall" in fu or "/login" in fu or "checkpoint" in fu or "/signup" in fu:
        return True
    # LinkedIn answers blocked guests with a redirect somewhere else (JobSpy checks the same thing)
    path = urlsplit(fu).path
    return bool(path) and (urlsplit(fu).hostname or "").endswith("linkedin.com") and not path.startswith(
        ("/jobs/view/", "/jobs-guest/", "/company/"))


def parse_job_page(page: Page, job_id: str) -> LinkedInJob:
    job = LinkedInJob(job_id)
    soup = page.soup

    a = soup.select_one("a.topcard__org-name-link, a[data-tracking-control-name*='topcard-org-name'], "
                        "a[data-tracking-control-name*='topcard_org_name']")
    if a:
        job.company_name = a.get_text(" ", strip=True)
        job.company_linkedin_url = a.get("href", "").split("?")[0]
    if not job.company_name:
        el = soup.select_one(".topcard__org-name, .top-card-layout__second-subline span, "
                             ".job-details-jobs-unified-top-card__company-name")
        if el:
            job.company_name = el.get_text(" ", strip=True)

    t = soup.select_one("h1.top-card-layout__title, h2.top-card-layout__title, .topcard__title, h1")
    if t:
        job.title = t.get_text(" ", strip=True)

    for d in _json_ld(page):
        if d.get("@type") == "JobPosting":
            org = d.get("hiringOrganization") or {}
            if isinstance(org, dict):
                job.company_name = job.company_name or org.get("name", "")
                same = org.get("sameAs") or org.get("url") or ""
                if isinstance(same, str) and "linkedin.com/company" in same and not job.company_linkedin_url:
                    job.company_linkedin_url = same.split("?")[0]
            job.title = job.title or d.get("title", "")

    # og:title is "<Company> hiring <Title> in <Location> | LinkedIn"
    if not job.company_name:
        og = soup.find("meta", property="og:title")
        m = re.match(r"^(.*?) hiring ", (og.get("content") if og else "") or page.title)
        if m:
            job.company_name = m.group(1).strip()

    # Fallback for the company link: a /company/<slug> link on the page. The top card comes first,
    # but "similar jobs" further down link to other companies, so prefer one named like the company.
    if not job.company_linkedin_url:
        cands = [(l, m.group(0)) for l in page.links
                 if (m := re.search(r"https?://[^?#]*linkedin\.com/company/[^/?#]+", l.url))]
        named = [u for l, u in cands if job.company_name and job.company_name.lower() in l.text.lower()]
        if named or cands:
            job.company_linkedin_url = (named or [cands[0][1]])[0]


    # External apply link lives in a hidden <code id="applyUrl"><!--"https://...externalApply...?url=..."--></code>
    code = soup.find("code", id="applyUrl")
    raw = ""
    if code:
        raw = code.decode_contents()
    else:
        m = re.search(r'id="applyUrl"[^>]*>\s*<!--\s*"([^"]+)"', page.html)
        raw = m.group(1) if m else ""
    m = re.search(r'"?(https?://[^"\s<>]+)"?', raw)
    if m:
        job.apply_url = _unwrap_linkedin_redirect(m.group(1).replace("&amp;", "&"))
    if not job.apply_url:
        m = re.search(r'externalApply/\d+\?url=([^"&\s]+)', page.html)
        if m:
            job.apply_url = unquote(m.group(1))
    return job


async def fetch_job(web: Web, job_id: str) -> tuple[LinkedInJob, list[str]]:
    """Returns the parsed job and the list of LinkedIn URLs that were tried."""
    tried = []
    last_err = ""
    best: LinkedInJob | None = None
    for url in (f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
                f"https://www.linkedin.com/jobs/view/{job_id}/"):
        tried.append(url)
        page = await web.get(url, render=False)
        if _is_blocked(page) or not page.ok:
            last_err = page.error or f"HTTP {page.status} ({page.final_url})"
            continue
        job = parse_job_page(page, job_id)
        if best is None:
            best = job
        else:  # merge: keep what we already have, fill the gaps
            for f in ("title", "company_name", "company_linkedin_url", "apply_url"):
                if not getattr(best, f) and getattr(job, f):
                    setattr(best, f, getattr(job, f))
        if best.company_linkedin_url and best.company_name:
            break
    if best and (best.company_name or best.company_linkedin_url):
        return best, tried
    if "HTTP 404" in last_err:
        last_err = "LinkedIn says this job posting doesn't exist any more (HTTP 404: removed or expired)"
    return LinkedInJob(job_id, blocked=True, error=last_err or "company not found on job page"), tried


def company_page_url(company_url: str) -> str:
    m = re.search(r"linkedin\.com/company/([^/?#]+)", company_url)
    if not m:
        return company_url
    return f"https://www.linkedin.com/company/{m.group(1)}/"


_SOCIAL = ("linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
           "glassdoor.", "crunchbase.com", "wikipedia.org", "tiktok.com", "github.com", "medium.com",
           "bit.ly", "lnkd.in", "t.co")


def parse_company_website(page: Page) -> str:
    soup = page.soup
    for hidden in soup.select(".sr-only, .visually-hidden"):  # "External link" label text
        hidden.decompose()
    sel = ("a[data-tracking-control-name='about_website'], "
           "[data-test-id='about-us__website'] a, "
           "a[data-tracking-control-name*='website']")
    for a in soup.select(sel):
        href = _unwrap_linkedin_redirect(a.get("href", ""))
        if href.startswith("http") and not any(s in href for s in _SOCIAL):
            return href
    # About section rendered as "Website <dd>example.com</dd>" without a link
    for dt in soup.find_all(["dt", "h3"]):
        if dt.get_text(strip=True).lower() == "website":
            dd = dt.find_next(["dd", "a", "span"])
            if dd:
                a = dd.find("a") if dd.name != "a" else dd
                href = _unwrap_linkedin_redirect(a.get("href", "")) if a else ""
                txt = dd.get_text(" ", strip=True)
                cand = href or txt
                if cand and not any(s in cand for s in _SOCIAL):
                    return cand if cand.startswith("http") else "https://" + cand
    for d in _json_ld(page):
        if d.get("@type") in ("Organization", "Corporation", "LocalBusiness"):
            for key in ("sameAs", "url"):
                v = d.get(key)
                vals = v if isinstance(v, list) else [v]
                for x in vals:
                    if isinstance(x, str) and x.startswith("http") and not any(s in x for s in _SOCIAL):
                        return x
    # Last resort: an outbound redirect link that isn't a social network
    for link in page.links:
        if "linkedin.com/redir/redirect" in link.url:
            href = _unwrap_linkedin_redirect(link.url)
            if not any(s in href for s in _SOCIAL):
                return href
    return ""


async def fetch_company_website(web: Web, company_url: str) -> tuple[str, str]:
    """Returns (website, error). LinkedIn often answers guests with HTTP 999 on company pages,
    so this tries the country page (de./uk./...), the www page, then a real headless browser."""
    import asyncio

    url = company_page_url(company_url)
    tries: list[tuple[str, bool | None]] = []
    m = re.match(r"https?://([a-z]{2})\.linkedin\.com/company/", company_url)
    if m and m.group(1) != "www":  # the country page (uk., de., ...) answers guests more often than www.
        tries.append((company_url.split("?")[0].rstrip("/") + "/", False))
    tries.append((url, False))
    tries.append((url, True))  # headless browser (skipped automatically if Playwright isn't installed)
    last = ""
    for i, (u, render) in enumerate(tries):
        if i:
            await asyncio.sleep(1.0)
        page = await web.get(u, render=render)
        if _is_blocked(page) or not page.ok:
            last = page.error or f"HTTP {page.status} ({page.final_url})"
            continue
        site = parse_company_website(page)
        if site:
            return site, ""
        last = "no website listed on the LinkedIn company page"
    return "", last
