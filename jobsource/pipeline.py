"""The whole agent: LinkedIn job URL -> company -> website -> careers page -> job list page."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .ats import match_ats
from .careers import CareersFinder, CareersResult
from .config import Settings, settings as default_settings
from .fetch import Web
from .linkedin import fetch_company_website, fetch_job, parse_job_id
from .llm import LLM
from .trace import StepCallback, Tracer
from .verify import probe_ats_by_slug, verify_ats
from .website import (distinctive_token_in, from_apply_url, guess_website, homepage_of, name_matches_domain,
                      search_website, verify_site)


@dataclass
class Result:
    input_url: str
    job_id: str = ""
    job_title: str = ""
    company_name: str = ""
    company_linkedin_url: str = ""
    company_website: str = ""
    website_source: str = ""
    apply_url: str = ""
    careers_page: str = ""
    job_list_url: str = ""
    ats_board: str = ""             # the job board behind a self-hosted list, if it lists this job
    status: str = "failed"          # success | partial | failed
    method: str = ""
    ats: str = ""
    verified: bool = False
    job_count: int | None = None
    note: str = ""
    failed_stage: str = ""          # linkedin | website | careers
    elapsed_s: float = 0.0
    steps: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobSourceAgent:
    def __init__(self, web: Web, llm: LLM | None = None, cfg: Settings | None = None) -> None:
        self.web = web
        self.llm = llm
        self.cfg = cfg or default_settings

    async def run(self, linkedin_url: str, on_step: StepCallback | None = None) -> Result:
        t0 = time.monotonic()
        tr = Tracer(on_step)
        res = Result(input_url=linkedin_url.strip())
        try:
            await self._run(res, tr)
        except Exception as e:  # never crash a batch because of one URL
            res.note = f"internal error: {type(e).__name__}: {e}"[:300]
            await tr.log("error", res.note, "", False)
        for f in ("job_list_url", "careers_page"):  # #fragments are tracking/UI state, not part of the page
            setattr(res, f, getattr(res, f).split("#")[0])
        res.elapsed_s = round(time.monotonic() - t0, 2)
        await tr.log("done", f"{res.status.upper()}: {res.job_list_url or res.note}", res.job_list_url,
                     res.status == "success")
        res.steps = tr.as_list()
        return res

    async def _run(self, res: Result, tr: Tracer) -> None:
        # ---- 1. LinkedIn ---------------------------------------------------------------
        job_id = parse_job_id(res.input_url)
        if not job_id:
            res.failed_stage, res.note = "linkedin", "not a LinkedIn job URL (no job id found)"
            await tr.log("linkedin", res.note, res.input_url, False)
            return
        res.job_id = job_id
        await tr.log("linkedin", f"Job id {job_id}; reading the public job page", res.input_url)
        job, _ = await fetch_job(self.web, job_id)
        res.job_title, res.company_name = job.title, job.company_name
        res.company_linkedin_url, res.apply_url = job.company_linkedin_url, job.apply_url
        if job.blocked:
            await tr.log("linkedin", f"LinkedIn didn't serve the job page: {job.error}", "", False)
            res.failed_stage, res.note = "linkedin", f"LinkedIn blocked/unavailable: {job.error}"
            return
        await tr.log("linkedin", f"Company: {job.company_name or '?'} | Job: {job.title[:60] or '?'}"
                                 + (f" | external apply link: {job.apply_url[:80]}" if job.apply_url else ""),
                     job.company_linkedin_url, True)

        # ---- 1b. Company website -------------------------------------------------------
        website, source = "", ""
        if job.company_linkedin_url:
            website, err = await fetch_company_website(self.web, job.company_linkedin_url)
            if website:
                source = "linkedin_company_page"
                await tr.log("website", f"Website from LinkedIn company page: {website}", website, True)
                from urllib.parse import urlsplit as _us
                _p = _us(website if "://" in website else "https://" + website)
                _shared = any((_p.hostname or "").endswith(d) for d in
                              ("gov.uk", "linktr.ee", "sites.google.com", "notion.site", "github.io", "wixsite.com"))
                # check the site's own front page (or, on shared hosts, the listed page itself)
                _check = website if _shared else f"https://{_p.netloc}/"
                _label = _p.hostname or ""
                if not name_matches_domain(job.company_name, website) and \
                        not distinctive_token_in(job.company_name, _label) and \
                        not await verify_site(self.web, _check, job.company_name):
                    # e.g. a news article about the company: its site doesn't mention the company at all
                    other = await guess_website(self.web, job.company_name, job.company_linkedin_url)
                    if not other and self.cfg.use_search_fallback:
                        for cand in await search_website(self.web, job.company_name):
                            if await verify_site(self.web, cand, job.company_name):
                                other = cand
                                break
                    if other:
                        await tr.log("website", f"That site doesn't look like {job.company_name}'s; using "
                                                f"{other} instead", other, True)
                        website, source = other, "domain_guess"
                    else:
                        try:
                            hp = await self.web.get(_check, render=False)
                        except Exception:  # noqa: BLE001
                            hp = None
                        # Only drop it when the site clearly belongs to someone else (e.g. an SAP video link:
                        # crawling SAP would return SAP's jobs). If we can't tell, keep LinkedIn's answer.
                        if hp is not None and hp.ok and not hp.looks_blocked and \
                                not distinctive_token_in(job.company_name, hp.title, hp.text(1500)):
                            await tr.log("website", f"That site doesn't mention {job.company_name} and no other site "
                                                    "was found; not crawling it", website, False)
                            website, source = "", ""
            else:
                await tr.log("website", f"LinkedIn company page: {err}", job.company_linkedin_url, False)
        if not website and job.apply_url:
            cand = from_apply_url(job.apply_url)
            if cand and (name_matches_domain(job.company_name, cand) or await verify_site(self.web, cand, job.company_name)):
                website, source = cand, "apply_link_domain"
                await tr.log("website", f"Website from the apply link's domain: {website}", website, True)
        if not website and job.company_name:
            await tr.log("website", "Trying likely domains for the company name", "")
            website = await guess_website(self.web, job.company_name, job.company_linkedin_url)
            if website:
                source = "domain_guess"
                await tr.log("website", f"Website found by checking likely domains: {website}", website, True)
        if not website and self.cfg.use_search_fallback and job.company_name:
            await tr.log("website", f"Searching the web for {job.company_name!r}'s website", "")
            for cand in await search_website(self.web, job.company_name):
                if await verify_site(self.web, cand, job.company_name):
                    website, source = cand, "web_search"
                    await tr.log("website", f"Website from web search: {website}", website, True)
                    break
        if not website and self.llm is not None and job.company_name:
            website = await self._llm_guess_site(job.company_name, job.title, tr)
            source = "llm_guess" if website else ""
        if website:  # LinkedIn sometimes lists a deep link (e.g. /contact) as the website: crawl from the root,
            from urllib.parse import urlsplit  # except on shared hosts (gov.uk/organisations/x, linktr.ee/x, ...)
            parts = urlsplit(website if "://" in website else "https://" + website)
            shared = ("gov.uk", "linktr.ee", "sites.google.com", "notion.site", "wixsite.com", "github.io",
                      "webflow.io", "carrd.co", "medium.com", "substack.com")
            host = (parts.hostname or "").lower()
            if any(host == d or host.endswith("." + d) for d in shared) and parts.path.strip("/"):
                website = f"https://{parts.netloc}{parts.path}"
            else:
                website = f"https://{parts.netloc}/"  # http:// sites redirect anyway; the crawler retries http if not
        res.company_website, res.website_source = website, source

        # ---- 2-3. Careers page -> job list ---------------------------------------------
        cr = CareersResult()
        if website:
            cr = await CareersFinder(self.web, tr, self.llm, self.cfg).find(website, job.company_name, job.title)
            if cr.status == "found":
                self._take(res, cr)
                if not res.ats and self.cfg.use_ats_probe and job.company_name:
                    # A company's own careers page often shows jobs from an ATS (Harvey: harvey.ai/careers is fed
                    # by jobs.ashbyhq.com/harvey). Report that board too, if it really lists this job.
                    hit = await probe_ats_by_slug(self.web, job.company_name, website, job.title)
                    if hit:
                        res.ats_board = hit[0].board_url
                        res.note += f"; the same jobs are on {hit[0].ats}: {hit[0].board_url}"
                        await tr.log("verify", f"The LinkedIn job is also on the {hit[0].ats} board behind this "
                                               f"page: {hit[0].board_url} ({hit[1]} open jobs)", hit[0].board_url, True)
                return
        else:
            await tr.log("website", "Company website not found", "", False)

        # ---- Fallbacks: the LinkedIn apply link, then ATS slug probing -----------------
        apply_ats = match_ats(job.apply_url) if job.apply_url else None
        if apply_ats:
            v = await verify_ats(self.web, apply_ats, job.title)
            await tr.log("fallback", f"Using the ATS board behind LinkedIn's apply link: {apply_ats.board_url} "
                                     f"({v.note})", apply_ats.board_url, v.ok)
            if v.ok:
                res.job_list_url, res.status, res.method = apply_ats.board_url, "success", "linkedin_apply_link_ats"
                res.ats, res.verified, res.job_count, res.note = apply_ats.ats, True, v.job_count, v.note
                res.careers_page = cr.careers_page
                return
        if self.cfg.use_ats_probe and job.company_name:
            await tr.log("fallback", "Probing common ATSs for a board under the company's name that lists this job", "")
            hit = await probe_ats_by_slug(self.web, job.company_name, website, job.title)
            if hit:
                m, count = hit
                res.job_list_url, res.status, res.method = m.board_url, "success", "ats_slug_probe"
                res.ats, res.verified, res.job_count = m.ats, True, count
                res.note = f"{m.ats} board '{m.slug}' has {count} open jobs, including the LinkedIn job's title"
                res.careers_page = cr.careers_page
                await tr.log("fallback", res.note, m.board_url, True)
                return
        if cr.status == "careers_only":
            res.careers_page = res.job_list_url = cr.url
            res.status, res.method, res.note = "partial", cr.method, cr.note
            res.failed_stage = "careers"
            return
        res.failed_stage = "careers" if website else "website"
        res.note = res.note or (cr.note or "no careers page found") if website else "company website not found"

    def _take(self, res: Result, cr: CareersResult) -> None:
        res.job_list_url, res.status, res.method = cr.url, "success", cr.method
        res.ats, res.verified, res.job_count, res.note = cr.ats, cr.verified, cr.job_count, cr.note
        res.careers_page = cr.careers_page

    async def _llm_guess_site(self, company: str, title: str, tr: Tracer) -> str:
        try:
            d = await self.llm.json(
                "Return JSON {\"url\": \"https://...\"} with the official homepage of the company, or {\"url\": \"\"} "
                "if you are not sure.", f"Company: {company}\nIt is hiring for: {title}")
        except Exception as e:
            await tr.log("website", f"LLM website guess failed: {e}"[:150], "", False)
            return ""
        url = str(d.get("url") or "")
        if url.startswith("http") and await verify_site(self.web, url, company):
            site = homepage_of(url)
            await tr.log("website", f"Website guessed by LLM and confirmed on the page: {site}", site, True)
            return site
        return ""
