"""Deciding whether a page really is a company's job list, and counting its jobs.

* ATS boards: ask the ATS's public job-board API how many jobs are open (Greenhouse, Lever,
  Ashby, Workable, Recruitee, SmartRecruiters). Others: the board page must load.
* Self-hosted pages: look for several links that point at individual job ads, or job-title-like
  link texts, or an "open positions" style heading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from .ats import AtsMatch, match_ats
from .fetch import Page, Web

ROLE_WORDS = re.compile(
    r"\b(engineer|developer|manager|designer|analyst|scientist|specialist|intern(ship)?|lead|director|"
    r"consultant|architect|recruiter|coordinator|associate|executive|representative|administrator|"
    r"technician|officer|head of|vp|president|accountant|counsel|attorney|lawyer|nurse|operator|"
    r"assistant|advisor|strategist|researcher|writer|editor|marketer|marketing|sales|support|"
    r"product|devops|sre|data|software|backend|frontend|full[- ]?stack|mobile|ios|android|"
    r"ingenieur|entwickler|kehittäjä|asiantuntija|utvecklare|développeur|ingénieur|desarrollador|"
    r"trainee|apprentice|graduate|junior|senior|staff|principal)\b",
    re.I,
)

JOB_LINK_RE = re.compile(
    r"(/(jobs?|careers?|positions?|openings?|vacanc(y|ies)|opportunit(y|ies)|roles?|job-?postings?|"
    r"requisitions?|job-?details?|jobdetail|job-?view|stellen(angebote|anzeigen)?|jobangebote|karriere|karriar|"
    r"kariera|carrieres?|carriere|"
    r"jobb|lediga-jobb|tyopaikat|avoimet-tyopaikat|rekry|ura|offres?|empleos?|vagas?|vacatures?|o|j)/[^/?#]{3,})"
    r"|[?&](gh_jid|jobid|job_id|jid|reqid|req_id|jobreq|pid)=",
    re.I,
)

# Links that look job-related but aren't job ads (templates, advice, salary guides, news)
NOT_JOB_AD = re.compile(
    r"(job-?descriptions?|/clients?/|/employers?/|salary|hiring-(advice|guide|tips)|career-?(advice|tips|guide)|"
    r"/blog|/news|/press|/events?/|/insights?/|/resources?/|/category/|/tag/|/page/\d)",
    re.I,
)

LISTING_PHRASES = re.compile(
    r"(open (positions|roles|jobs|vacancies)|current (openings|vacancies|opportunities)|job openings|"
    r"available positions|all (jobs|openings|positions)|"
    r"no open positions|no current openings|there are no (open|current)|search jobs|job search|"
    r"avoimet työpaikat|lediga jobb|offene stellen|offres d'emploi|vacantes|posizioni aperte|vacatures)",
    re.I,
)

@dataclass
class ListCheck:
    is_list: bool
    job_links: int
    titled_links: int
    phrase: bool
    score: float


def _slug_words(url: str) -> str:
    seg = [p for p in urlsplit(url).path.split("/") if p]
    return re.sub(r"[-_]+", " ", seg[-1]) if seg else ""


def check_job_list(page: Page, careers_page: bool = False) -> ListCheck:
    if not page.ok:
        return ListCheck(False, 0, 0, False, 0)
    base_host = urlsplit(page.base).hostname or ""
    base_path = urlsplit(page.base).path.rstrip("/")
    job_links = 0
    titled = 0
    child_jobs = 0
    external_ads = 0
    for link in page.links:
        host = urlsplit(link.url).hostname or ""
        same_site = host.split(".")[-2:] == base_host.split(".")[-2:]
        if not same_site and not match_ats(link.url):
            # Job ads hosted on a job board we don't know (Jobylon, Join, a local ATS...): an outside link that looks
            # like a job ad on a host that looks like a job/recruiting service
            if (JOB_LINK_RE.search(link.url) and re.search(r"(job|career|recruit|talent|hire|hiring|apply|ats|vacanc)",
                                                            host)) and not NOT_JOB_AD.search(link.url):
                external_ads += 1
            continue
        if NOT_JOB_AD.search(link.url) or link.url.rstrip("/") == page.base.rstrip("/"):
            continue
        if LISTING_PHRASES.search(link.text):  # "Open positions" leads *to* a list; it isn't a job ad
            continue
        path_hit = bool(JOB_LINK_RE.search(link.url))
        label = link.text if 3 <= len(link.text) <= 160 else _slug_words(link.url)
        title_hit = bool(ROLE_WORDS.search(label) or ROLE_WORDS.search(_slug_words(link.url)))
        if path_hit:
            job_links += 1
        if path_hit and title_hit:
            titled += 1
        # /karriere/ -> /karriere/angular-entwickler-m-w-d/ : a job ad one level below this page
        lpath = urlsplit(link.url).path.rstrip("/")
        if same_site and base_path and lpath.startswith(base_path + "/") and \
                lpath.count("/") == base_path.count("/") + 1 and ROLE_WORDS.search(_slug_words(link.url)):
            child_jobs += 1
    text = page.text(20000)
    phrase = bool(LISTING_PHRASES.search(text))
    # Rows of job titles without links (some sites use JS click handlers)
    title_lines = len(re.findall(r"(?:^|\s)(?:senior |junior |lead |staff )?[A-Z][\w/&,-]+(?: [\w/&,-]+){0,5} "
                                 r"(?:Engineer|Developer|Manager|Designer|Analyst|Scientist|Specialist|Intern)\b",
                                 text))
    job_links += external_ads
    score = titled * 2 + job_links + child_jobs + (3 if phrase else 0) + min(title_lines, 10) * 0.5
    # A list needs links to job ads. Phrases and job-title-looking text alone are too easy to fake
    # (a careers page that says "open roles" and quotes "Senior Engineer at X" isn't a list).
    if len(page.api_jobs) >= 2:  # the page downloaded a list of jobs (drawn by JavaScript)
        return ListCheck(True, max(job_links, len(page.api_jobs)), len(page.api_jobs), phrase, score + 10)
    is_list = titled >= 2 or job_links >= 4 or child_jobs >= 2 or (phrase and job_links >= 2) \
        or bool(re.search(r"(there are )?no (open positions|current openings|open roles|vacancies)( at the moment|"
                          r" right now| currently)?", text, re.I) and phrase) \
        or (careers_page and max(titled, child_jobs) >= 1) \
        or external_ads >= 2 or (careers_page and external_ads >= 1)
    return ListCheck(is_list, job_links, max(titled, child_jobs), phrase, score)


def _norm_title(t: str) -> str:
    t = re.sub(r"\((m|f|w|d|x|h|mwd|fmx|all genders?|m/w/d|f/m/x|w/m/d|m/f/d|h/f|f/h)[^)]*\)", " ", t or "", flags=re.I)
    return " ".join(re.findall(r"[a-z0-9äöüåéèß+#]+", t.lower()))


def title_on_page(job_title: str, page: Page) -> bool:
    """Does the LinkedIn job's title appear on this page (as text or in a link)?"""
    nt = _norm_title(job_title)
    if len(nt) < 4:
        return False
    hay = _norm_title(page.text(60000) + " " + " ".join(l.text for l in page.links) + " "
                      + " ".join(_slug_words(l.url) for l in page.links))
    return nt in hay or title_in_list(job_title, page.api_jobs)


async def ats_jobs(web: Web, m: AtsMatch) -> tuple[int | None, list[str]]:
    """(number of open jobs, their titles) via the ATS's public API; (None, []) if there's no usable API."""
    s = m.slug

    def titles(items, key="title"):
        return [str(i.get(key) or i.get("text") or i.get("name") or "") for i in items if isinstance(i, dict)]

    if m.ats == "greenhouse":
        code, data = await web.get_json(f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs")
        return (len(data.get("jobs", [])), titles(data.get("jobs", []))) if isinstance(data, dict) else (None, [])
    if m.ats == "lever":
        host = "api.eu.lever.co" if m.api_host == "eu" else "api.lever.co"
        code, data = await web.get_json(f"https://{host}/v0/postings/{s}?mode=json")
        return (len(data), titles(data, "text")) if isinstance(data, list) else (None, [])
    if m.ats == "ashby":
        code, data = await web.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{s}")
        return (len(data.get("jobs", [])), titles(data.get("jobs", []))) if isinstance(data, dict) else (None, [])
    if m.ats == "workable":
        code, data = await web.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{s}")
        return (len(data.get("jobs", [])), titles(data.get("jobs", []))) if isinstance(data, dict) else (None, [])
    if m.ats == "recruitee":
        code, data = await web.get_json(f"https://{s}.recruitee.com/api/offers/")
        return (len(data.get("offers", [])), titles(data.get("offers", []))) if isinstance(data, dict) else (None, [])
    if m.ats == "smartrecruiters":
        code, data = await web.get_json(f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100")
        if isinstance(data, dict):
            return int(data.get("totalFound", 0)), titles(data.get("content", []), "name")
        return None, []
    if m.ats == "personio":
        page = await web.get(f"https://{s}.jobs.personio.de/xml", render=False)
        if page.ok and "<position" in page.html:
            names = re.findall(r"<name>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</name>", page.html, re.S)
            return page.html.count("<position>"), names
        return None, []
    if m.ats == "teamtailor":
        page = await web.get(m.board_url, render=False)
        if page.ok and "teamtailor" in page.html.lower():
            jobs = [l.text for l in page.links if "/jobs/" in l.url and re.search(r"/jobs/\d+", l.url)]
            return (len(jobs) or None), jobs  # read from the page, not an API: 0 means "couldn't tell"
        return None, []
    return None, []


async def ats_job_count(web: Web, m: AtsMatch) -> int | None:
    return (await ats_jobs(web, m))[0]


def title_in_list(job_title: str, titles: list[str]) -> bool:
    nt = _norm_title(job_title)
    if len(nt) < 4:
        return False
    return any(nt == _norm_title(t) or nt in _norm_title(t) or (len(_norm_title(t)) > 6 and _norm_title(t) in nt)
               for t in titles if t)


@dataclass
class AtsVerdict:
    ok: bool
    job_count: int | None
    note: str
    on_board: bool = False   # the LinkedIn job is on this board (when the board's API tells us)


async def verify_ats(web: Web, m: AtsMatch, job_title: str = "") -> AtsVerdict:
    count, titles = await ats_jobs(web, m)
    if count == 0:  # the LinkedIn job is open, so its real board can't be empty
        return AtsVerdict(False, 0, f"{m.ats} board has 0 open jobs (so it isn't where this job is posted)")
    if count is not None:
        on_board = bool(job_title) and title_in_list(job_title, titles)
        return AtsVerdict(True, count, f"{m.ats} API: {count} open jobs"
                          + ("; the LinkedIn job is on this board" if on_board else ""), on_board)
    page = await web.get(m.board_url, render=False)  # status is enough; boards are JS apps anyway
    if page.ok and not page.looks_blocked:
        return AtsVerdict(True, None, f"{m.ats} board loads (HTTP {page.status})")
    if page.looks_blocked:  # bot wall on the ATS itself: the URL shape is still trustworthy
        return AtsVerdict(True, None, f"{m.ats} board (bot check prevented a content check)")
    return AtsVerdict(False, None, f"{m.ats} board did not load: {page.error or page.status}")


def slug_candidates(company: str, website: str = "") -> list[str]:
    from .website import _extract, name_tokens

    toks = name_tokens(company)
    cands: list[str] = []
    if toks:
        cands += ["".join(toks), "-".join(toks)]  # never a lone first word ("silver", "enterprise"): too shared
    if website:
        label = _extract(website).domain
        if label:
            cands += [label, label.replace("-", "")]
    seen, out = set(), []
    for c in cands:
        if c and len(c) >= 3 and c not in seen:
            seen.add(c)
            out.append(c)
    return out[:4]


async def probe_ats_by_slug(web: Web, company: str, website: str = "",
                            job_title: str = "") -> tuple[AtsMatch, int] | None:
    """Last resort: does <company> have a public board on a common ATS under an obvious slug?
    A slug guess is only trusted when the LinkedIn job itself is on that board: names like
    'enterprise' or 'harvey' are shared by many companies."""
    import asyncio

    if not job_title:
        return None
    cands: list[AtsMatch] = []
    for slug in slug_candidates(company, website):
        for ats, board in (("greenhouse", f"https://job-boards.greenhouse.io/{slug}"),
                           ("ashby", f"https://jobs.ashbyhq.com/{slug}"),
                           ("lever", f"https://jobs.lever.co/{slug}"),
                           ("workable", f"https://apply.workable.com/{slug}/"),
                           ("smartrecruiters", f"https://careers.smartrecruiters.com/{slug}"),
                           ("recruitee", f"https://{slug}.recruitee.com/"),
                           ("personio", f"https://{slug}.jobs.personio.de/"),
                           ("teamtailor", f"https://{slug}.teamtailor.com/jobs")):
            cands.append(AtsMatch(ats, slug, board))
    sem = asyncio.Semaphore(8)

    async def check(m: AtsMatch):
        async with sem:
            try:
                return await asyncio.wait_for(ats_jobs(web, m), timeout=12)
            except Exception:
                return None, []

    from .website import compact
    full = compact(company)
    one_word_title = len(_norm_title(job_title).split()) < 2  # "Designer", "RN": too common to identify a board
    results = await asyncio.gather(*(check(m) for m in cands))
    for m, (count, titles) in zip(cands, results):  # first in priority order that lists the job
        if count and title_in_list(job_title, titles):
            if one_word_title and m.slug.replace("-", "").lower() != full:
                continue
            return m, count
    return None
