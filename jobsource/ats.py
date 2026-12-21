"""Applicant Tracking System (ATS) registry.

Most companies don't host their job list themselves: their "Careers" page links to, or
embeds, a board on an ATS (Ashby, Greenhouse, Lever, Workday, ...). Each ATS has a stable
URL shape, so once we see *any* URL on an ATS (a single job, an embed script, an API call)
we can turn it into the company's board root, which is the job list page.

`match_ats(url)` returns the board root for a URL or None. `find_ats_urls(text)` scans raw
HTML/JS for ATS URLs, which also catches boards that are loaded by scripts or iframes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class AtsMatch:
    ats: str          # e.g. "ashby"
    slug: str         # company identifier on the ATS
    board_url: str    # the job list page
    api_host: str = ""  # region-specific host hints (e.g. eu)


_LOCALE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")
_RESERVED = {"", "www", "app", "api", "embed", "static", "assets", "cdn", "help", "support", "careers", "jobs",
             # the ATSs' own service hosts (tracking scripts, widgets), not company boards
             "careers-analytics", "analytics", "tracking", "widget", "widgets", "media", "images", "j", "o"}


def _segs(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def _clean_slug(s: str) -> str:
    return s.strip().strip("/").split("?")[0].split("#")[0]


def match_ats(url: str) -> AtsMatch | None:  # noqa: C901 - a flat list of rules reads best
    try:
        u = urlsplit(url.strip())
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if not host:
        return None
    segs = _segs(u.path)
    q = parse_qs(u.query)
    s0 = _clean_slug(segs[0]) if segs else ""

    # --- Ashby ---------------------------------------------------------------------
    if host == "jobs.ashbyhq.com" and s0 and s0.lower() not in {"api"}:
        return AtsMatch("ashby", s0, f"https://jobs.ashbyhq.com/{s0}")
    if host == "api.ashbyhq.com" and len(segs) >= 3 and segs[0] == "posting-api":
        slug = segs[2]
        return AtsMatch("ashby", slug, f"https://jobs.ashbyhq.com/{slug}")

    # --- Greenhouse ----------------------------------------------------------------
    gh_hosts = {"boards.greenhouse.io", "job-boards.greenhouse.io",
                "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}
    if host in gh_hosts:
        eu = ".eu." in host
        board_host = "job-boards.eu.greenhouse.io" if eu else "job-boards.greenhouse.io"
        slug = ""
        if s0 == "embed":
            slug = (q.get("for") or [""])[0]
        elif s0 not in _RESERVED:
            slug = s0
        if slug:
            return AtsMatch("greenhouse", slug, f"https://{board_host}/{slug}", "eu" if eu else "")
    if host == "boards-api.greenhouse.io" and len(segs) >= 3 and segs[1] == "boards":
        slug = segs[2]
        return AtsMatch("greenhouse", slug, f"https://job-boards.greenhouse.io/{slug}")

    # --- Lever ---------------------------------------------------------------------
    if host in {"jobs.lever.co", "jobs.eu.lever.co"} and s0 and s0 not in _RESERVED:
        return AtsMatch("lever", s0, f"https://{host}/{s0}", "eu" if ".eu." in host else "")
    if host in {"api.lever.co", "api.eu.lever.co"} and len(segs) >= 3 and segs[1] == "postings":
        jh = "jobs.eu.lever.co" if ".eu." in host else "jobs.lever.co"
        return AtsMatch("lever", segs[2], f"https://{jh}/{segs[2]}", "eu" if ".eu." in host else "")

    # --- Workday -------------------------------------------------------------------
    if re.fullmatch(r"[\w-]+\.wd\d+\.myworkdayjobs\.com", host):
        tenant = host.split(".")[0]
        rest = segs
        if len(rest) >= 4 and rest[0] == "wday" and rest[1] == "cxs":  # API path
            site = rest[3]
            return AtsMatch("workday", f"{tenant}/{site}", f"https://{host}/{site}")
        if rest and _LOCALE.match(rest[0]):
            rest = rest[1:]
        if rest and rest[0] not in {"job", "details"}:
            site = rest[0]
            return AtsMatch("workday", f"{tenant}/{site}", f"https://{host}/{site}")
    if re.fullmatch(r"wd\d+\.myworkdaysite\.com", host) and len(segs) >= 3 and segs[0] == "recruiting":
        return AtsMatch("workday", f"{segs[1]}/{segs[2]}", f"https://{host}/recruiting/{segs[1]}/{segs[2]}")

    # --- Workable ------------------------------------------------------------------
    if host == "apply.workable.com":
        if s0 == "api" and len(segs) >= 5 and segs[3] == "accounts":
            return AtsMatch("workable", segs[4], f"https://apply.workable.com/{segs[4]}/")
        if s0 and s0 not in _RESERVED and s0 != "api":
            return AtsMatch("workable", s0, f"https://apply.workable.com/{s0}/")
    m = re.fullmatch(r"([\w-]+)\.workable\.com", host)
    if m and m.group(1) not in _RESERVED | {"apply", "jobs", "www"}:
        return AtsMatch("workable", m.group(1), f"https://apply.workable.com/{m.group(1)}/")

    # --- SmartRecruiters -------------------------------------------------------------
    if host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"} and s0 and s0 not in _RESERVED \
            and s0.lower() not in {"oneclick-ui", "sr-jobs"}:
        return AtsMatch("smartrecruiters", s0, f"https://careers.smartrecruiters.com/{s0}")

    # --- Subdomain-per-company ATSs ---------------------------------------------------
    sub_rules = [
        (r"([\w-]+)\.recruitee\.com", "recruitee", "https://{s}.recruitee.com/"),
        (r"([\w-]+)\.(?:[a-z]{2}\.)?teamtailor\.com", "teamtailor", None),
        (r"([\w-]+)\.bamboohr\.com", "bamboohr", "https://{s}.bamboohr.com/careers"),
        (r"([\w-]+)\.breezy\.hr", "breezy", "https://{s}.breezy.hr/"),
        (r"([\w-]+)\.applytojob\.com", "jazzhr", "https://{s}.applytojob.com/apply"),
        (r"([\w-]+)\.jobs\.personio\.(?:de|com)", "personio", None),
        (r"([\w-]+)\.pinpointhq\.com", "pinpoint", "https://{s}.pinpointhq.com/"),
        (r"([\w-]+)\.homerun\.co", "homerun", "https://{s}.homerun.co/"),
        (r"([\w-]+)\.factorialhr\.com", "factorial", "https://{s}.factorialhr.com/"),
        (r"([\w-]+)\.eightfold\.ai", "eightfold", "https://{s}.eightfold.ai/careers"),
        (r"([\w-]+)\.avature\.net", "avature", None),
    ]
    for pat, name, tmpl in sub_rules:
        m = re.fullmatch(pat, host)
        if m and m.group(1).lower() not in _RESERVED:
            s = m.group(1)
            if tmpl:
                return AtsMatch(name, s, tmpl.format(s=s))
            if name == "teamtailor":
                return AtsMatch(name, s, f"https://{host}/jobs")
            if name == "personio":
                return AtsMatch(name, s, f"https://{host}/")
            if name == "avature":
                seg = segs[0] if segs else "careers"
                if re.search(r"community|login|profile|register", seg, re.I):
                    seg = "careers"  # a talent-community sign-up page, not the job search
                return AtsMatch(name, s, f"https://{host}/{seg}")

    # --- Path-per-company ATSs --------------------------------------------------------
    if host == "jobs.jobvite.com" and s0 and s0 not in _RESERVED:
        return AtsMatch("jobvite", s0, f"https://jobs.jobvite.com/{s0}/jobs")
    if host == "ats.rippling.com" and s0 and s0 not in _RESERVED:
        return AtsMatch("rippling", s0, f"https://ats.rippling.com/{s0}/jobs")
    if host == "join.com" and len(segs) >= 2 and segs[0] == "companies":
        return AtsMatch("join", segs[1], f"https://join.com/companies/{segs[1]}")
    if host == "jobs.gem.com" and s0 and s0 not in _RESERVED:
        return AtsMatch("gem", s0, f"https://jobs.gem.com/{s0}")
    if host == "app.dover.com" and len(segs) >= 2 and segs[0] == "jobs":
        return AtsMatch("dover", segs[1], f"https://app.dover.com/jobs/{segs[1]}")
    if host == "jobs.polymer.co" and s0 and s0 not in _RESERVED:
        return AtsMatch("polymer", s0, f"https://jobs.polymer.co/{s0}")
    if host in {"www.comeet.com", "comeet.com"} and len(segs) >= 3 and segs[0] == "jobs":
        return AtsMatch("comeet", segs[1], f"https://www.comeet.com/jobs/{segs[1]}/{segs[2]}")
    if host in {"www.ycombinator.com"} and len(segs) >= 3 and segs[0] == "companies" and segs[2] == "jobs":
        return AtsMatch("ycombinator", segs[1], f"https://www.ycombinator.com/companies/{segs[1]}/jobs")

    # --- Enterprise ATSs (keep the tenant-specific part of the URL) -------------------
    if host.endswith(".icims.com") and not host.startswith("www."):
        return AtsMatch("icims", host.split(".")[0], f"https://{host}/jobs/search?ss=1")
    if host.endswith(".taleo.net"):
        if "careersection" in segs:
            i = segs.index("careersection")
            if i + 1 < len(segs):
                base = "/".join(segs[: i + 2])
                return AtsMatch("taleo", host.split(".")[0], f"https://{host}/{base}/jobsearch.ftl")
    if host.endswith(".successfactors.com") or host.endswith(".successfactors.eu"):
        comp = (q.get("company") or [""])[0]
        if comp:
            return AtsMatch("successfactors", comp, f"https://{host}/career?company={comp}")
    if host.endswith(".oraclecloud.com") and "CandidateExperience" in u.path and "sites" in segs:
        i = segs.index("sites")
        if i + 1 < len(segs):
            base = "/".join(segs[: i + 2])
            return AtsMatch("oracle", segs[i + 1], f"https://{host}/{base}")
    if re.fullmatch(r"recruiting\d?\.ultipro\.com", host) and "JobBoard" in segs:
        i = segs.index("JobBoard")
        if i + 1 < len(segs):
            base = "/".join(segs[: i + 2])
            return AtsMatch("ukg", segs[0], f"https://{host}/{base}")
    if host == "recruiting.paylocity.com" and "All" in segs:
        i = segs.index("All")
        if i + 1 < len(segs):
            base = "/".join(segs[: i + 2])
            return AtsMatch("paylocity", segs[i + 1], f"https://{host}/{base}")
    if host == "workforcenow.adp.com" and "cid" in q:
        cid = q["cid"][0]
        return AtsMatch("adp", cid, f"https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid={cid}")
    # --- UK public sector -----------------------------------------------------------
    if host in {"www.jobs.nhs.uk", "jobs.nhs.uk", "beta.jobs.nhs.uk"} and "/candidate/" in u.path:
        board = url.split("#")[0]
        return AtsMatch("nhs_jobs", (q.get("employerName") or q.get("keyword") or [s0])[0], board)
    if host.endswith(".trac.jobs") and host.split(".")[0] not in _RESERVED:
        return AtsMatch("trac", host.split(".")[0], f"https://{host}/")
    return None


# Hosts we scan raw HTML/JS for. Kept broad on purpose; match_ats() does the precise work.
_ATS_URL_RE = re.compile(
    r"""https?:(?:\\?/){2}(?:[\w.-]+\.)?(?:ashbyhq\.com|greenhouse\.io|lever\.co|myworkdayjobs\.com|"""
    r"""myworkdaysite\.com|workable\.com|smartrecruiters\.com|recruitee\.com|teamtailor\.com|bamboohr\.com|"""
    r"""breezy\.hr|applytojob\.com|personio\.(?:de|com)|pinpointhq\.com|homerun\.co|factorialhr\.com|"""
    r"""eightfold\.ai|avature\.net|jobvite\.com|rippling\.com|join\.com|gem\.com|dover\.com|polymer\.co|"""
    r"""comeet\.com|icims\.com|taleo\.net|successfactors\.(?:com|eu)|oraclecloud\.com|ultipro\.com|"""
    r"""paylocity\.com|adp\.com|jobs\.nhs\.uk|trac\.jobs)(?:\\/|[^\s"'<>)\\])*""",
    re.I,
)


_match_ats_raw = match_ats


def match_ats(url: str) -> AtsMatch | None:  # noqa: F811 - wrapper with a sanity check on the slug
    m = _match_ats_raw(url)
    if m and len(m.slug.split("/")[-1]) < 3 and m.ats not in ("workday",):
        return None  # "ni", "j", "o": fragments of URLs, not company boards
    return m


def find_ats_urls(text: str) -> list[str]:
    """All ATS-looking URLs in raw HTML or JS (including JSON-escaped ones like https:\\/\\/...)."""
    out = []
    for m in _ATS_URL_RE.finditer(text or ""):
        url = m.group(0).replace("\\/", "/").replace("&amp;", "&")
        out.append(url.rstrip(".,;"))
    return out


def is_ats_url(url: str) -> bool:
    return match_ats(url) is not None
