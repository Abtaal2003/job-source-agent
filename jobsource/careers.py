"""Step 2-3: company website -> careers page -> job list page.

A best-first crawl over the company's own site, cheapest signals first:

  1. ATS detection on every page: links, iframes and raw HTML/JS are scanned for ATS URLs
     (Ashby, Greenhouse, Lever, Workday, ...). An ATS board root *is* the job list page.
  2. Link scoring: "Careers", "Jobs", "Join us", "Open positions" (in a dozen languages), in the
     link text and the URL path, plus careers./jobs. subdomains. Highest score is fetched next.
  3. Self-hosted job lists are recognised by many links to individual job ads.
  4. Common paths (/careers, /jobs, careers.<domain>, ...) and sitemap.xml if links run dry.
  5. An LLM web agent (optional) that reads the page and chooses what to click, when the
     rules above don't reach a job list.

Returns the job list URL plus how it was found and how it was verified.
"""
from __future__ import annotations

import heapq
import re
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .ats import AtsMatch, find_ats_urls, match_ats
from .config import Settings, settings as default_settings
from .fetch import Link, Page, Web
from .llm import LLM
from .trace import Tracer
from .verify import check_job_list, title_on_page, verify_ats
from .website import compact, registrable_domain

CAREER_TEXT = re.compile(
    r"(\bcareers?\b|\bjobs?\b|join (us|our team|the team)|work(ing)? (with|at|for) us|we('re| are) hiring|now hiring|"
    r"vacanc(y|ies)|open (roles|positions)|life at |karriere|stellenangebote|offene stellen|työpaikat|\brekry|"
    r"\bura\b|tule meille|lediga jobb|jobba (hos|på)|karriär|\bjobb\b|carrières?|emplois?|rejoignez|empleos?|"
    r"trabaja con nosotros|únete|carreiras|\bvagas\b|trabalhe conosco|lavora con noi|carriere|vacatures|"
    r"werken bij|kariera|\bpraca\b|채용|採用|招聘|加入我们)",
    re.I,
)
LISTING_TEXT = re.compile(
    r"(open (positions|roles|jobs|vacancies)|view (all )?(open )?(jobs|roles|positions|openings|vacancies)|"
    r"see (all )?(our )?(open )?(jobs|roles|positions|openings)|browse (all )?(jobs|roles|openings)|"
    r"current (openings|vacancies|opportunities)|job openings|search (all )?jobs|explore (open )?(jobs|roles|"
    r"opportunities|careers)|find (your|a) (job|role)|all (jobs|openings|positions)|available positions|"
    r"apply now|find a job|job vacancies|avoimet työpaikat|alle jobs|offene stellen|toutes les offres|ver vacantes)",
    re.I,
)
CAREER_PATH = re.compile(
    r"(^|/)(careers?|jobs?|join(-?us)?|work-?with-?us|work-?at-?\w+|hiring|vacancies|open-?positions|openings|"
    r"opportunities|karriere|jobs-?karriere|stellenangebote|tyopaikat|rekry|ura|karriar|jobb|carrieres?|emplois?|"
    r"empleos?|carreiras|vagas|lavora-?con-?noi|vacatures|werken-?bij|kariera)(/|$|\.html?$)",
    re.I,
)
NEGATIVE = re.compile(
    r"(/blog|/news|/press|/articles?/|/posts?/|/events?/|/webinar|/customers?/|case-stud|/podcast|privacy|"
    r"/advice/|/insights?/|/stories/|/guides?/|/whitepapers?/|/ebooks?/|"
    r"/terms|cookie|/login|sign-?in|sign-?up|/docs?/|/help|/support|investor|/legal|/resources?/|"
    r"careers?-(advice|tips|guide)|job-(seekers|search-tips)|job-?descriptions?|/clients?/|/employers?/|"
    r"salary-(guide|survey|calculator)|hiring-(advice|guide|tips)|\.pdf$)",
    re.I,
)
SOCIAL = ("linkedin.com", "facebook.com", "twitter.com", "x.com/", "instagram.com", "youtube.com",
          "glassdoor.", "indeed.", "tiktok.com", "github.com", "medium.com", "apps.apple.com", "play.google.com")

GUESS_PATHS = ["/careers", "/jobs", "/careers/jobs", "/company/careers", "/about/careers", "/join-us",
               "/work-with-us", "/en/careers", "/about-us/careers", "/careers/open-positions",
               "/karriere", "/karriar", "/ura", "/rekry", "/vacatures"]


@dataclass
class CareersResult:
    url: str = ""
    status: str = "not_found"     # found | careers_only | not_found
    method: str = ""              # homepage_ats | crawl_ats | crawl_list | guess_* | llm_agent | ...
    ats: str = ""
    verified: bool = False
    job_count: int | None = None
    note: str = ""
    careers_page: str = ""        # the human-facing careers page we passed through, if any
    pages_fetched: int = 0
    visited: list[str] = field(default_factory=list)
    job_links: int = 0            # how many job-ad links the list page had (to compare candidate lists)


def score_link(link: Link, site_domain: str) -> float:
    u, text = link.url, link.text or ""
    low = u.lower()
    if any(s in low for s in SOCIAL):
        return -100
    if match_ats(u):
        return 100
    parts = urlsplit(u)
    host = (parts.hostname or "").lower()
    path = parts.path.lower()
    s = 0.0
    if CAREER_TEXT.search(text):
        s += 10
    if LISTING_TEXT.search(text):
        s += 12
    if CAREER_PATH.search(path):
        s += 8
    if re.match(r"^(careers?|jobs?|karriere|join|work|hiring|rekry|jobb)[.-]", host):
        s += 9
    same = registrable_domain(u) == site_domain
    if not same and s < 9:
        s -= 15  # an external site that doesn't even look like a careers site
    if NEGATIVE.search(low):
        s -= 14
    if re.search(r"(cookie|privacy|settings|preferences|\blog ?in\b|sign ?(in|up)|terms|accessibility|"
                 r"newsletter|subscribe|talent community|job alert)", text, re.I):
        s -= 20
    if link.context in ("nav", "footer", "header"):
        s += 1
    s -= 0.4 * len([p for p in path.split("/") if p])
    return s


def _rank_ats(page: Page, company: str) -> list[AtsMatch]:
    hits: Counter[str] = Counter()
    by_board: dict[str, AtsMatch] = {}
    sources = [l.url for l in page.links] + find_ats_urls(page.html)
    for u in sources:
        m = match_ats(u)
        if m:
            hits[m.board_url] += 1
            by_board[m.board_url] = m
    cname = compact(company)

    def key(board: str) -> tuple:
        m = by_board[board]
        slug = re.sub(r"[^a-z0-9]", "", m.slug.lower())
        name_match = bool(cname) and (cname in slug or (len(slug) >= 3 and slug in cname))
        return (name_match, hits[board])

    return [by_board[b] for b in sorted(hits, key=key, reverse=True)]


def _is_careers_page(page: Page) -> bool:
    path = urlsplit(page.base).path
    host = urlsplit(page.base).hostname or ""
    h1 = page.soup.find(["h1"])
    h1t = h1.get_text(" ", strip=True) if h1 else ""
    return bool(CAREER_PATH.search(path) or re.match(r"^(careers?|jobs?)\.", host)
                or CAREER_TEXT.search(page.title) or CAREER_TEXT.search(h1t))


class CareersFinder:
    def __init__(self, web: Web, tracer: Tracer, llm: LLM | None = None, cfg: Settings | None = None) -> None:
        self.web = web
        self.tr = tracer
        self.llm = llm
        self.cfg = cfg or default_settings
        self.job_title = ""
        self.pending: CareersResult | None = None
        self._rendered: set[str] = set()

    async def _try_page(self, page: Page, company: str, depth: int, res: CareersResult,
                        method_ats: str, method_list: str) -> bool:
        """Checks one page for an ATS board or a self-hosted job list. Fills `res` on success."""
        own = match_ats(page.base)
        ranked = ([own] if own else []) + [m for m in _rank_ats(page, company) if not own or m.board_url != own.board_url]
        good: list[tuple] = []
        for m in ranked[:4]:
            v = await verify_ats(self.web, m, self.job_title)
            await self.tr.log("verify", f"{m.ats} board {m.board_url}: {v.note}", m.board_url, v.ok)
            if v.ok:
                good.append((m, v))
                if v.on_board or len(ranked) == 1:
                    break
        if good:
            # Several boards (e.g. one per region): prefer the one that lists the LinkedIn job
            # prefer: lists the LinkedIn job > has open jobs (more first) > unknown count
            m, v = sorted(good, key=lambda mv: (not mv[1].on_board, mv[1].job_count is None,
                                                -(mv[1].job_count or 0)))[0]
            res.url, res.status, res.method, res.ats = m.board_url, "found", method_ats, m.ats
            res.verified, res.job_count, res.note = True, v.job_count, v.note
            if depth > 0 and _is_careers_page(page):
                res.careers_page = page.base
            return True
        if depth > 0:
            chk = check_job_list(page, careers_page=_is_careers_page(page))
            has_job = bool(self.job_title) and title_on_page(self.job_title, page)
            if not chk.is_list and _is_careers_page(page):
                # Jobs in an embedded widget (<iframe>): load the widget's own page and look there
                for fl in [l for l in page.links if l.context == "iframe"][:2]:
                    fpage = await self.web.get(fl.url, render=False)
                    if not fpage.ok:
                        continue
                    fchk = check_job_list(fpage, careers_page=True)
                    if fchk.is_list:
                        chk = fchk
                        has_job = has_job or (bool(self.job_title) and title_on_page(self.job_title, fpage))
                        await self.tr.log("careers", f"Found the jobs in the page's embedded widget: {fl.url}",
                                          fl.url, True)
                        break
            from .verify import ROLE_WORDS
            ad_title = bool(ROLE_WORDS.search(page.title)) or bool(re.search(
                r"\((m|w|f|d|x)\s*/\s*(m|w|f|d|x)(\s*/\s*(m|w|f|d|x))?\)|\bausbildung\b|\bpraktikum\b|\bapprentice",
                page.title, re.I))
            one_ad = chk.job_links <= 1 and not page.api_jobs and ad_title and not CAREER_TEXT.search(page.title)
            if one_ad:
                pass  # e.g. "Art Director E-Commerce (m/w/d) | Company": a job ad, not the list of jobs
            elif chk.is_list or (has_job and chk.job_links >= 1):
                if page.api_jobs:
                    note = f"self-hosted list: {len(page.api_jobs)} jobs in the data the page loads"
                else:
                    note = f"self-hosted list: {chk.job_links} job links, {chk.titled_links} with role titles"
                note += "; the LinkedIn job is listed here" if has_job else ""
                cand = CareersResult(url=page.base, status="found", method=method_list, verified=True,
                                     note=note, careers_page=page.base,
                                     job_count=len(page.api_jobs) or None)
                cand.job_links = chk.job_links
                if has_job or not self.job_title:
                    _fill(res, cand)
                    await self.tr.log("verify", res.note, page.base, True)
                    return True
                if self.pending is not None and _is_careers_page(page) and \
                        chk.job_links >= max(6, 1.5 * getattr(self.pending, "job_links", 0)):
                    self.pending = cand  # a fuller list than the one we had (e.g. /jobs vs a careers home)
                if self.pending is None:  # a list, but not obviously the one with this job: look a bit further
                    self.pending = cand
                    await self.tr.log("verify", note + " (the LinkedIn job's title isn't on it; checking a "
                                                       "few more pages first)", page.base, True)
        return False

    async def find(self, website: str, company: str, job_title: str = "") -> CareersResult:
        res = CareersResult()
        self.job_title = job_title
        self.pending: CareersResult | None = None
        renders_left = 2
        extra_after_pending = 3
        import time as _time
        home = await self.web.get(website)
        res.pages_fetched += 1
        for alt in (_alt_home(website), website.replace("https://", "http://", 1)):
            if home.ok:
                break
            if alt and alt != website:
                home = await self.web.get(alt)
                res.pages_fetched += 1
        if not home.ok:
            await self.tr.log("careers", f"Homepage didn't load ({home.error or home.status}); trying the usual "
                                         "careers addresses directly", website, False)
            host = urlsplit(website if "://" in website else "https://" + website).hostname or ""
            dom = registrable_domain("https://" + host) or host
            extra = [f"https://www.{dom}/", f"https://{dom}/"] if host not in (dom, "www." + dom) else []
            for g in [f"https://careers.{dom}/", f"https://jobs.{dom}/", f"https://career.{dom}/",
                      f"https://{host}/careers", f"https://{host}/jobs"] + extra:
                gp = await self.web.get(g)
                res.pages_fetched += 1
                is_main = g in extra
                if gp.ok and not gp.looks_blocked and (is_main or _is_careers_page(gp) or _rank_ats(gp, company)):
                    await self.tr.log("careers", f"Found {gp.title[:60]!r}", gp.base, True)
                    if not is_main and await self._try_page(gp, company, 1, res, "guess_ats", "guess_list"):
                        return res
                    home = gp  # crawl on from here (the careers page, or the company's main site)
                    break
            if not home.ok or home.looks_blocked:
                res.note = "homepage unreachable (blocked or down)"
                return res
        site_domain = registrable_domain(home.base)
        await self.tr.log("careers", f"Loaded homepage{' (rendered)' if home.rendered else ''}: "
                                     f"{home.title[:70]!r}, {len(home.links)} link{'s' if len(home.links) != 1 else ''}",
                          home.base, True)
        res.visited.append(home.base)

        if await self._try_page(home, company, 0, res, "homepage_ats", "homepage_list"):
            return res

        frontier: list[tuple[float, int, str, str]] = []
        queued: set[str] = {home.base.rstrip("/")}

        def push(links: list[Link], depth: int, min_score: float = 5) -> None:
            for link in links:
                key = link.url.rstrip("/")
                if key in queued:
                    continue
                sc = score_link(link, site_domain)
                if sc >= min_score:
                    queued.add(key)
                    heapq.heappush(frontier, (-sc, depth, link.url, link.text))

        push(home.links, 1)
        top = sorted(frontier)[:3]
        if top:
            await self.tr.log("careers", "Best candidate links: " +
                              "; ".join(f"{t[3][:30]!r} ({-t[0]:.0f})" for t in top), "", None)

        guessed = False
        best_careers: Page | None = None
        deadline = _time.monotonic() + self.cfg.crawl_seconds  # counted from here: a slow homepage doesn't eat it
        while res.pages_fetched < self.cfg.max_pages:
            if _time.monotonic() > deadline:
                await self.tr.log("careers", f"Time budget ({self.cfg.crawl_seconds:.0f}s) used up", "")
                break
            if self.pending is not None:
                # Already have a job list; only keep going for strong candidates, briefly
                if extra_after_pending <= 0 or not frontier or -frontier[0][0] < 10:
                    break
                extra_after_pending -= 1
            if not frontier:
                if guessed:
                    break
                guessed = True
                await self.tr.log("careers", "No convincing link left; trying common careers URLs and sitemap", "")
                for g in await self._guesses(home, site_domain):
                    key = g.rstrip("/")
                    if key not in queued:
                        queued.add(key)
                        heapq.heappush(frontier, (-6.0, 1, g, "[guess]"))
                if not frontier:
                    break
                continue
            neg, depth, url, text = heapq.heappop(frontier)
            # A JS-heavy site would be rendered page after page; after a few renders, stick to plain HTTP
            rendered_so_far = sum(1 for v in res.visited if v in self._rendered)
            page = await self.web.get(url, render=False if rendered_so_far >= 4 else None)
            if page.rendered:
                self._rendered.add(page.base)
            res.pages_fetched += 1
            if not page.ok or page.status == 404:
                if text != "[guess]":
                    await self.tr.log("careers", f"Couldn't load {text[:40]!r} ({page.error or page.status})", url, False)
                continue
            if text == "[guess]" and (
                    (not _is_careers_page(page) and not _rank_ats(page, company))
                    or page.text(600) == home.text(600)):
                continue  # a guessed URL that redirected somewhere irrelevant, or a soft-404 app shell
            if page.base.split("#")[0].rstrip("/") in {v.split("#")[0].rstrip("/") for v in res.visited}:
                continue  # redirected to a page we've already checked
            res.visited.append(page.base)
            await self.tr.log("careers", f"Opened {text[:40]!r} -> {page.title[:60]!r}"
                                         f"{' (rendered)' if page.rendered else ''}", page.base, None)
            method = "guess" if text == "[guess]" else "crawl"
            if await self._try_page(page, company, depth, res, f"{method}_ats", f"{method}_list"):
                return res
            if (_is_careers_page(page) and not page.rendered and renders_left > 0
                    and getattr(self.web, "browser", None) is not None and not _is_single_job_ad(page)):
                renders_left -= 1
                # A careers page whose job list is loaded by JavaScript: render it once and look again
                rpage = await self.web.get(page.base, render=True)
                res.pages_fetched += 1
                if rpage.ok:
                    await self.tr.log("careers", "Rendered the careers page in a headless browser to see "
                                                 "JavaScript-loaded jobs", rpage.base, None)
                    if await self._try_page(rpage, company, depth, res, f"{method}_ats", f"{method}_list"):
                        return res
                    page = rpage
            if _is_careers_page(page) and (best_careers is None or LISTING_TEXT.search(text or "")):
                best_careers = page  # "See open positions" targets beat generic careers pages
            if depth < self.cfg.max_depth:
                # On a careers page, "View open positions" style links matter most
                push(page.links, depth + 1, min_score=7 if _is_careers_page(page) else 9)

        if self.pending is not None:
            _fill(res, self.pending)
            await self.tr.log("verify", f"Using the job list found earlier: {res.url}", res.url, True)
            return res

        # Rules didn't reach a job list. Let the LLM agent drive from the best page we have.
        if self.llm is not None:
            start = best_careers or home
            self.pending = None
            if await self._agent(start, company, site_domain, res):
                return res

        if best_careers is not None:
            res.url, res.status, res.method = best_careers.base, "careers_only", "crawl_careers_page"
            res.careers_page = best_careers.base
            res.note = "careers page found, but no job list could be confirmed on it"
            await self.tr.log("careers", res.note, best_careers.base, None)
        return res

    async def _guesses(self, home: Page, site_domain: str) -> list[str]:
        scheme_host = f"{urlsplit(home.base).scheme}://{urlsplit(home.base).netloc}"
        out = [scheme_host + p for p in GUESS_PATHS]
        out += [f"https://careers.{site_domain}/", f"https://jobs.{site_domain}/", f"https://career.{site_domain}/",
                f"https://join.{site_domain}/"]
        sm = await self.web.get(scheme_host + "/sitemap.xml", render=False)
        if sm.ok:
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sm.html)
            sub = [l for l in locs if l.endswith(".xml")][:3]
            for s in sub:
                if re.search(r"(page|career|job|main|post-type-page)", s, re.I):
                    p2 = await self.web.get(s, render=False)
                    if p2.ok:
                        locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", p2.html)
            hits = [l for l in locs if CAREER_PATH.search(urlsplit(l).path) and not NEGATIVE.search(l)]
            hits.sort(key=lambda l: len(urlsplit(l).path))
            out = hits[:4] + out
        return out

    async def _agent(self, start: Page, company: str, site_domain: str, res: CareersResult) -> bool:
        await self.tr.log("agent", f"LLM web agent takes over from {start.base}", start.base)
        page = start
        history: list[str] = []
        for step in range(self.cfg.agent_max_steps):
            links = sorted(page.links, key=lambda l: score_link(l, site_domain), reverse=True)[:60]
            listing = "\n".join(f"[{i}] {l.text[:80] or '(no text)'} -> {l.url}" for i, l in enumerate(links))
            system = (
                "You are a web navigation agent. Goal: reach the page that LISTS the open jobs of the company "
                f"'{company}' (its job board: on its own site or on an ATS like Greenhouse, Lever, Ashby, Workday). "
                "A general 'Careers' or culture page is NOT enough if it links on to a list of jobs. "
                "Reply with JSON only, one of: "
                '{"action":"click","index":N,"reason":"..."} | '
                '{"action":"done","reason":"this page lists the jobs"} | '
                '{"action":"give_up","reason":"..."}'
            )
            user = (f"Current URL: {page.base}\nTitle: {page.title}\nVisited: {history}\n\n"
                    f"Page text (truncated):\n{page.text(1800)}\n\nLinks:\n{listing}")
            try:
                d = await self.llm.json(system, user)
            except Exception as e:
                await self.tr.log("agent", f"LLM call failed: {type(e).__name__}: {e}"[:200], "", False)
                return False
            action = d.get("action")
            await self.tr.log("agent", f"Step {step + 1}: {action} - {str(d.get('reason', ''))[:120]}", page.base)
            if action == "done":
                if await self._try_page(page, company, 1, res, "llm_agent_ats", "llm_agent"):
                    return True
                if self.pending is not None:  # a confirmed list the model is happy with
                    _fill(res, self.pending)
                    return True
                # The model is confident but our checks found too few job links (e.g. JS click rows)
                res.url, res.status, res.method, res.verified = page.base, "found", "llm_agent", False
                res.note = "LLM agent judged this page to be the job list (not independently confirmed)"
                res.careers_page = page.base
                return True
            if action != "click":
                return False
            try:
                nxt = links[int(d.get("index"))]
            except Exception:
                return False
            history.append(page.base)
            page = await self.web.get(nxt.url)
            res.pages_fetched += 1
            if not page.ok:
                await self.tr.log("agent", f"Couldn't load {nxt.url}", nxt.url, False)
                return False
            if await self._try_page(page, company, 1, res, "llm_agent_ats", "llm_agent"):
                return True
            if self.pending is not None:
                _fill(res, self.pending)
                return True
        return False


def _fill(res: CareersResult, cand: CareersResult) -> None:
    for f in ("url", "status", "method", "ats", "verified", "job_count", "note", "careers_page"):
        setattr(res, f, getattr(cand, f))


def _is_single_job_ad(page: Page) -> bool:
    """A page for one job (no point rendering it to look for a list)."""
    if '"JobPosting"' in page.html or "'JobPosting'" in page.html:
        return True
    from .verify import ROLE_WORDS, _slug_words

    segs = [p for p in urlsplit(page.base).path.split("/") if p]
    return len(segs) >= 2 and bool(CAREER_PATH.search("/" + "/".join(segs[:-1]) + "/")) \
        and bool(ROLE_WORDS.search(_slug_words(page.base)))


def _alt_home(url: str) -> str:
    p = urlsplit(url if "://" in url else "https://" + url)
    host = p.hostname or ""
    if not host:
        return ""
    alt = host[4:] if host.startswith("www.") else "www." + host
    return f"https://{alt}/"
