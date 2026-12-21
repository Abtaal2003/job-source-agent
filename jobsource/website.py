"""Step 1b: fallbacks for finding the company website when LinkedIn doesn't give it.

Order: domain of the external apply link (if it isn't an ATS) -> web search -> LLM guess.
Every candidate is checked by loading it and matching the company name against the page.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

import tldextract

from .ats import is_ats_url
from .fetch import Web

_extract = tldextract.TLDExtract(suffix_list_urls=())  # bundled snapshot, no network needed

_SUFFIXES = {"inc", "llc", "ltd", "limited", "gmbh", "oy", "oyj", "ab", "as", "sa", "srl", "bv", "nv", "plc",
             "corp", "corporation", "co", "company", "group", "holdings", "the", "ag", "pte", "pty", "spa",
             "sas", "kk", "lp", "llp", "pvt", "private", "technologies", "technology", "labs", "hq"}

_NOT_COMPANY_SITES = ("linkedin.", "glassdoor.", "indeed.", "crunchbase.", "wikipedia.", "facebook.", "twitter.",
                      "x.com", "instagram.", "youtube.", "bloomberg.", "zoominfo.", "pitchbook.", "builtin.",
                      "wellfound.", "angel.co", "duckduckgo.", "google.", "bing.", "yelp.", "trustpilot.",
                      "ziprecruiter.", "monster.", "dnb.com", "owler.", "rocketreach.", "apollo.io", "tracxn.",
                      "cbinsights.", "github.", "medium.", "reddit.", "quora.", "levels.fyi", "comparably.",
                      "theorg.com", "craft.co", "signalhire.", "lusha.", "kununu.", "stepstone.")


def registrable_domain(url: str) -> str:
    ext = _extract(url)
    if not ext.domain:
        return ""
    return f"{ext.domain}.{ext.suffix}" if ext.suffix else ext.domain


def homepage_of(url: str) -> str:
    d = registrable_domain(url)
    return f"https://{d}/" if d else ""


def fold(text: str) -> str:
    """Lowercase ASCII: Mühlbauer -> muehlbauer, Düren -> dueren, Société -> societe."""
    import unicodedata
    t = (text or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("æ", "ae"), ("ø", "o"), ("å", "a")):
        t = t.replace(a, b)
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()


_GENERIC_WORDS = {"group", "international", "consulting", "services", "service", "solutions", "technologies",
                  "technology", "systems", "global", "bank", "insurance", "organization", "organisation", "company",
                  "holding", "holdings", "partners", "management", "networks", "network", "logistics", "express",
                  "talent", "customer", "success", "the", "and", "media", "digital", "software", "health"}


def distinctive_token_in(name: str, *texts: str) -> bool:
    """A distinctive word of the company name (not 'group', 'consulting'...) appears in the texts."""
    hay = re.sub(r"[^a-z0-9]", "", fold(" ".join(texts)))
    toks = [t for t in name_tokens(name) if len(t) >= 4 and t not in _GENERIC_WORDS]
    return any(t in hay for t in toks)


def name_tokens(name: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", fold(name).replace("&", " and "))
    return [w for w in words if w not in _SUFFIXES]


def compact(name: str) -> str:
    return "".join(name_tokens(name))


def name_matches_domain(name: str, url: str) -> bool:
    label = (_extract(url).domain or "").lower().replace("-", "")
    toks = name_tokens(name)
    if not label or not toks:
        return False
    c = "".join(toks)
    if c and (c in label or label in c) and len(label) >= 3:
        return True
    first = toks[0]
    return len(first) >= 4 and first in label


def name_matches_page(name: str, title: str, text: str) -> bool:
    toks = name_tokens(name)
    if not toks:
        return False
    hay = fold(f"{title} {text[:3000]}")
    if " ".join(toks) in re.sub(r"[^a-z0-9]+", " ", hay):
        return True
    return compact(name) in re.sub(r"[^a-z0-9]", "", hay)


def from_apply_url(apply_url: str) -> str:
    """careers.acme.com/job/123 -> https://acme.com/   (but not for ATS hosts like greenhouse.io)."""
    if not apply_url or is_ats_url(apply_url):
        return ""
    host = (urlsplit(apply_url).hostname or "").lower()
    if not host or any(s in host for s in _NOT_COMPANY_SITES):
        return ""
    return homepage_of(apply_url)


_PARKED = re.compile(r"(domain (is|may be) for sale|buy this domain|this domain is parked|domain parking|"
                     r"domain registered at|registered at safenames|this domain (has been|is) registered|"
                     r"domain name is registered|parked free|parkingcrew|bodis\.com|afternic|"
                     r"hugedomains|sedo\.com|dan\.com|godaddy.*(auction|for sale)|website coming soon|"
                     r"under construction)", re.I)


async def verify_site(web: Web, url: str, company: str) -> bool:
    """The page loads, isn't a parked domain, and names the company (or its domain does)."""
    import asyncio

    try:
        page = await asyncio.wait_for(web.get(url, render=False), timeout=15)
    except asyncio.TimeoutError:
        return False
    label = (_extract(page.base or url).domain or "").lower().replace("-", "")
    if page.looks_blocked and label and label == compact(company):
        return True  # a bot wall on exactly <companyname>.<tld>: very likely the real site
    if not page.ok:
        return False
    text = page.text(3000)
    if _PARKED.search(f"{page.title} {text[:1500]}") or \
            re.search(r"[\w-]+\.[a-z]{2,}\s+(is\s+)?(for sale|available)", f"{page.title} {text[:300]}", re.I) or \
            re.search(r"spaceship\.com|dan\.com|sedo\b|undeveloped\.com", text[:3000], re.I):
        return False
    return name_matches_page(company, page.title, text) or (
        name_matches_domain(company, page.base) and len(text) > 200)


# LinkedIn country subdomain -> the country's usual company TLD
_COUNTRY_TLD = {"uk": "co.uk", "de": "de", "fi": "fi", "se": "se", "no": "no", "dk": "dk", "nl": "nl",
                "be": "be", "fr": "fr", "es": "es", "it": "it", "pt": "pt", "ie": "ie", "ch": "ch", "at": "at",
                "pl": "pl", "cz": "cz", "au": "com.au", "nz": "co.nz", "ca": "ca", "in": "in", "sg": "sg",
                "br": "com.br", "mx": "com.mx", "za": "co.za", "ae": "ae", "jp": "co.jp", "pk": "pk"}


def domain_candidates(company: str, company_linkedin_url: str = "") -> list[str]:
    """Likely homepages from the company name and its LinkedIn slug, e.g.
    'AF Selection' + uk.linkedin.com/company/af-selection -> afselection.co.uk, af-selection.co.uk, ..."""
    bases: list[str] = []
    toks = name_tokens(company)
    m = re.search(r"linkedin\.com/company/([^/?#]+)", company_linkedin_url or "")
    slug_toks = [t for t in re.split(r"[-_]+", m.group(1).lower()) if t and t not in _SUFFIXES
                 and not t.isdigit()] if m else []
    for t in (toks, slug_toks):
        if t:
            bases += ["".join(t), "-".join(t)]
    bases = [b for i, b in enumerate(bases) if b and len(b) >= 3 and b not in bases[:i]]
    cc = re.match(r"https?://([a-z]{2})\.linkedin\.com", company_linkedin_url or "")
    tlds = ([_COUNTRY_TLD[cc.group(1)]] if cc and cc.group(1) in _COUNTRY_TLD else []) + ["com", "io", "ai", "co"]
    out = []
    # A LinkedIn slug like "harvey-ai" or "acme-io" usually spells the real domain: try harvey.ai first
    raw = [t for t in re.split(r"[-_]+", m.group(1).lower()) if t] if m else []
    if len(raw) >= 2 and raw[-1] in ("ai", "io", "app", "co", "com", "dev", "tech", "so", "xyz", "net", "org"):
        out.append(f"https://{''.join(raw[:-1])}.{raw[-1]}/")
    for b in bases[:3]:
        for t in tlds:
            u = f"https://{b}.{t}/"
            if u not in out:
                out.append(u)
    return out[:14]


async def guess_website(web: Web, company: str, company_linkedin_url: str = "") -> str:
    """Tries the likely domains in parallel; returns the first (in priority order) that verifies."""
    import asyncio

    cands = domain_candidates(company, company_linkedin_url)
    if not cands:
        return ""
    sem = asyncio.Semaphore(6)

    async def check(u: str) -> bool:
        async with sem:
            return await verify_site(web, u, company)

    results = await asyncio.gather(*(check(u) for u in cands))
    for u, ok in zip(cands, results):
        if ok:
            return u
    return ""


def _decode_bing(u: str) -> str:
    """bing.com/ck/a?...&u=a1<base64 url> -> the real result URL."""
    import base64

    v = parse_qs(urlsplit(u).query).get("u", [""])[0]
    if v.startswith("a1"):
        v = v[2:]
        try:
            return base64.urlsafe_b64decode(v + "=" * (-len(v) % 4)).decode("utf-8", "replace")
        except Exception:
            return ""
    return ""


def _unwrap_result(u: str) -> str:
    if "duckduckgo.com/l/" in u:
        uddg = parse_qs(urlsplit(u).query).get("uddg")
        return unquote(uddg[0]) if uddg else ""
    if "bing.com/ck/a" in u:
        return _decode_bing(u)
    return u


# Only real result links: each engine marks them with its own classes
_RESULT_SELECTORS = {
    "ddg": "a.result__a, a.result__url",
    "ddg_lite": "a.result-link, td a[href*='uddg=']",
    "bing": "li.b_algo h2 a, li.b_algo a.tilk, #b_results h2 a, #b_results cite",
}


def result_urls(page, engine: str) -> list[str]:
    from urllib.parse import urljoin

    out = []
    for a in page.soup.select(_RESULT_SELECTORS[engine]):
        href = a.get("href", "")
        if not href and a.name == "cite":  # Bing shows the result's address as text in <cite>
            txt = re.sub(r"\s*›\s*", "/", a.get_text(" ", strip=True)).split(" ")[0]
            href = txt if txt.startswith("http") else ("https://" + txt if "." in txt else "")
        u = _unwrap_result(urljoin(page.base, href))
        if u.startswith("http") and "duckduckgo.com" not in u and "bing.com" not in u and u not in out:
            out.append(u)
    return out


SEARCH_ENGINES = (
    ("ddg", "https://html.duckduckgo.com/html/?q={q}"),
    ("ddg_lite", "https://lite.duckduckgo.com/lite/?q={q}"),
    ("bing", "https://www.bing.com/search?q={q}&setlang=en&cc=US"),
)


async def search_website(web: Web, company: str, hint: str = "") -> list[str]:
    """Web search (DuckDuckGo HTML, DuckDuckGo Lite, Bing). Returns candidate homepages, best first."""
    import asyncio

    q = quote_plus(" ".join(x for x in (company, hint, "official website") if x))
    out: list[str] = []
    for engine, tmpl in SEARCH_ENGINES:
        try:
            page = await asyncio.wait_for(web.get(tmpl.format(q=q), render=False), timeout=12)
        except asyncio.TimeoutError:
            continue
        if not page.ok:
            continue
        urls = result_urls(page, engine)
        if not urls and engine == "bing" and getattr(web, "browser", None) is not None:
            # Bing sometimes sends script clients a page without results; a real browser gets them
            try:
                page = await asyncio.wait_for(web.get(tmpl.format(q=q), render=True), timeout=25)
                urls = result_urls(page, engine) if page.ok else []
            except asyncio.TimeoutError:
                urls = []
        for u in urls:
            if any(s in u for s in _NOT_COMPANY_SITES) or is_ats_url(u):
                continue
            hp = homepage_of(u)
            if hp and hp not in out:
                out.append(hp)
        if out:
            break
    out.sort(key=lambda h: 0 if name_matches_domain(company, h) else 1)
    return out[:3]
