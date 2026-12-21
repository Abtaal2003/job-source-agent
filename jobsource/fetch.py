"""Fetching pages: plain HTTP first, a headless browser when a site needs JavaScript or blocks bots.

Every fetcher returns a `Page`. The rest of the agent only talks to the `Web` interface
(`await web.get(url)`), so tests can swap in a fake web without touching the logic.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from .config import Settings, settings as default_settings

log = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]

_CHALLENGE_MARKERS = (
    "just a moment...", "cf-browser-verification", "challenge-platform", "attention required! | cloudflare",
    "enable javascript and cookies to continue", "please enable js", "ddos protection by",
    "checking your browser", "px-captcha", "_incapsula_resource",
)


@dataclass
class Link:
    url: str
    text: str
    context: str = ""  # "nav", "footer", "header" or "" (where on the page the link sits)


@dataclass
class Page:
    url: str
    final_url: str = ""
    status: int = 0
    html: str = ""
    error: str | None = None
    rendered: bool = False
    api_jobs: list[str] = field(default_factory=list)  # job titles found in JSON the page downloaded (browser only)
    _soup: BeautifulSoup | None = field(default=None, repr=False)
    _links: list[Link] | None = field(default=None, repr=False)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400 and bool(self.html) and not self.error

    @property
    def soup(self) -> BeautifulSoup:
        if self._soup is None:
            try:
                self._soup = BeautifulSoup(self.html or "", "lxml")
            except Exception:  # pragma: no cover - lxml missing
                self._soup = BeautifulSoup(self.html or "", "html.parser")
        return self._soup

    @property
    def base(self) -> str:
        return self.final_url or self.url

    @property
    def title(self) -> str:
        t = self.soup.title
        return (t.get_text(" ", strip=True) if t else "")[:200]

    def text(self, limit: int = 4000) -> str:
        soup = BeautifulSoup(self.html or "", "lxml")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        return txt[:limit]

    @property
    def links(self) -> list[Link]:
        if self._links is None:
            self._links = extract_links(self)
        return self._links

    @property
    def looks_blocked(self) -> bool:
        if self.status in (401, 403, 429, 503, 999):
            return True
        head = (self.html or "")[:6000].lower()
        return any(m in head for m in _CHALLENGE_MARKERS)

    @property
    def looks_thin(self) -> bool:
        """Little to click on but lots of script: probably a JS-rendered app shell."""
        if not self.ok:
            return False
        n_links, n_scripts = len(self.links), self.html.count("<script")
        return (n_links < 3 and n_scripts >= 1) or (n_links < 6 and n_scripts >= 3)


def normalize_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url.lstrip("/")
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, ""))


def extract_links(page: Page) -> list[Link]:
    soup = page.soup
    base = page.base
    seen: set[str] = set()
    out: list[Link] = []

    def ctx_of(tag) -> str:
        for parent in tag.parents:
            name = getattr(parent, "name", None)
            if name in ("nav", "footer", "header"):
                return name
        return ""

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        absu = urljoin(base, href)
        if not absu.startswith("http"):
            continue
        absu = absu.split("#")[0]
        text = " ".join(a.get_text(" ", strip=True).split())
        if not text:
            text = a.get("aria-label") or a.get("title") or ""
            if not text:
                img = a.find("img")
                text = (img.get("alt") if img else "") or ""
            if not text and a.parent is not None:
                # card layouts: an empty link laid over a card whose text sits next to it
                ptxt = " ".join(a.parent.get_text(" ", strip=True).split())
                if 0 < len(ptxt) <= 160:
                    text = ptxt
        key = absu
        if key in seen:
            continue
        seen.add(key)
        out.append(Link(absu, text[:120], ctx_of(a)))
    # iframes and buttons with data-href / onclick location changes
    for fr in soup.find_all("iframe", src=True):
        u = urljoin(base, fr["src"])
        if u.startswith("http") and u not in seen:
            seen.add(u)
            out.append(Link(u, "[iframe]", "iframe"))
    for el in soup.find_all(attrs={"data-href": True}):
        u = urljoin(base, el["data-href"])
        if u.startswith("http") and u not in seen:
            seen.add(u)
            out.append(Link(u, " ".join(el.get_text(" ", strip=True).split())[:120], ""))
    return out


class Web(Protocol):
    async def get(self, url: str, render: bool | None = None) -> Page: ...
    async def get_json(self, url: str) -> tuple[int, object | None]: ...
    async def close(self) -> None: ...


class HostLimiter:
    """Keeps a polite minimum gap between requests to the same host (LinkedIn especially)."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def wait(self, host: str, gap: float) -> None:
        if gap <= 0:
            return
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            last = self._last.get(host, 0.0)
            delay = last + gap - now
            if delay > 0:
                await asyncio.sleep(delay + random.uniform(0, gap / 3))
            self._last[host] = loop.time()


class HttpWeb:
    """httpx-based fetcher with an optional headless-browser fallback."""

    def __init__(self, cfg: Settings | None = None) -> None:
        self.cfg = cfg or default_settings
        self.ua = random.choice(USER_AGENTS)
        headers = {
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        kw = dict(headers=headers, follow_redirects=True, timeout=self.cfg.request_timeout,
                  limits=httpx.Limits(max_connections=20, max_keepalive_connections=10))
        self.client = httpx.AsyncClient(**kw, **_proxy_kw(self.cfg.proxy_url))
        self.li_client = (
            httpx.AsyncClient(**kw, **_proxy_kw(self.cfg.linkedin_proxy_url))
            if self.cfg.linkedin_proxy_url else self.client
        )
        self.browser: BrowserWeb | None = None
        if self.cfg.browser_mode != "never":
            self.browser = BrowserWeb(self.cfg, self.ua)
        self.limiter = HostLimiter()
        self.cache: dict[str, Page] = {}

    async def _http(self, url: str) -> Page:
        host = urlsplit(url).hostname or ""
        is_li = host.endswith("linkedin.com")
        client = self.li_client if is_li else self.client
        # all LinkedIn hosts (www., uk., de., ...) share one polite rate limit
        await self.limiter.wait("linkedin.com" if is_li else host, self.cfg.linkedin_delay_s if is_li else 0.3)
        page = await self._http_once(client, url)
        for pause in (6, 20):  # rate limited: back off (twice, longer the second time), then try again
            if not (is_li and page.status == 429):
                break
            await asyncio.sleep(pause + random.uniform(0, 4))
            await self.limiter.wait("linkedin.com", self.cfg.linkedin_delay_s)
            page = await self._http_once(client, url)
        return page

    async def _http_once(self, client: httpx.AsyncClient, url: str) -> Page:
        try:
            async with client.stream("GET", url) as r:
                ctype = r.headers.get("content-type", "")
                body = b""
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > self.cfg.max_body_bytes:
                        break
                if "html" not in ctype and "xml" not in ctype and "text" not in ctype and ctype:
                    return Page(url, str(r.url), r.status_code, "", error=f"non-html content: {ctype}")
                enc = r.encoding or "utf-8"
                html = body.decode(enc, errors="replace")
                return Page(url, str(r.url), r.status_code, html)
        except Exception as e:  # network errors, TLS, timeouts
            return Page(url, url, 0, "", error=f"{type(e).__name__}: {e}"[:300])

    async def get(self, url: str, render: bool | None = None) -> Page:
        url = normalize_url(url)
        key = f"{url}|{bool(render)}"
        if key in self.cache:
            return self.cache[key]
        page: Page | None = None
        want_browser = render is True or self.cfg.browser_mode == "always"
        if not want_browser:
            page = await self._http(url)
        if self.browser and (want_browser or (render is None and page is not None and
                                               (page.looks_blocked or page.looks_thin or page.status == 0))):
            # LinkedIn only goes through the browser when explicitly asked (render=True)
            if want_browser or not (urlsplit(url).hostname or "").endswith("linkedin.com"):
                bpage = await self.browser.get(url)
                if bpage.ok or page is None:
                    page = bpage
        if page is None:  # browser wanted but disabled
            page = await self._http(url)
        self.cache[key] = page
        return page

    async def get_json(self, url: str) -> tuple[int, object | None]:
        try:
            r = await self.client.get(url, headers={"Accept": "application/json"})
            if r.status_code >= 400:
                return r.status_code, None
            return r.status_code, r.json()
        except Exception:
            return 0, None

    async def close(self) -> None:
        await self.client.aclose()
        if self.li_client is not self.client:
            await self.li_client.aclose()
        if self.browser:
            await self.browser.close()


def _proxy_kw(proxy: str | None) -> dict:
    if not proxy:
        return {}
    # httpx >= 0.26 uses `proxy=`; older versions used `proxies=`
    import inspect

    if "proxy" in inspect.signature(httpx.AsyncClient.__init__).parameters:
        return {"proxy": proxy}
    return {"proxies": proxy}  # pragma: no cover


class BrowserWeb:
    """Headless Chromium via Playwright. Started lazily and shared across requests."""

    def __init__(self, cfg: Settings, ua: str) -> None:
        self.cfg = cfg
        self.ua = ua
        self._pw = None
        self._browser = None
        self._lock = asyncio.Lock()
        self._sem = asyncio.Semaphore(3)
        self.available: bool | None = None

    async def _ensure(self) -> bool:
        if self.available is False:
            return False
        if self._browser:
            return True
        async with self._lock:
            if self._browser:
                return True
            try:
                from playwright.async_api import async_playwright

                self._pw = await async_playwright().start()
                kw = {"headless": True, "args": ["--disable-blink-features=AutomationControlled", "--no-sandbox"]}
                if self.cfg.browser_channel:
                    kw["channel"] = self.cfg.browser_channel
                self._browser = await self._pw.chromium.launch(**kw)
                self.available = True
            except Exception as e:
                log.warning("Headless browser unavailable (%s); continuing with plain HTTP only", e)
                self.available = False
        return bool(self.available)

    async def get(self, url: str) -> Page:
        if not await self._ensure():
            return Page(url, url, 0, "", error="browser unavailable")
        async with self._sem:
            ctx = await self._browser.new_context(user_agent=self.ua, locale="en-US",
                                                  viewport={"width": 1366, "height": 900})
            try:
                async def _block(route):
                    if route.request.resource_type in {"image", "media", "font"}:
                        await route.abort()
                    else:
                        await route.continue_()

                await ctx.route("**/*", _block)
                page = await ctx.new_page()
                seen_requests: list[str] = []
                page.on("request", lambda req: seen_requests.append(req.url))
                # Record JSON the page downloads: job lists drawn by JavaScript come from there
                json_tasks: list[asyncio.Task] = []
                api_jobs: list[str] = []

                async def _read_json(r) -> None:
                    try:
                        if r.request.resource_type not in ("xhr", "fetch"):
                            return
                        if "json" not in (r.headers.get("content-type") or ""):
                            return
                        body = await r.body()
                        if len(body) > 4_000_000:
                            return
                        import json as _json
                        from .jobfeed import job_titles_from_json

                        titles = job_titles_from_json(_json.loads(body))
                        if len(titles) > len(api_jobs):
                            api_jobs[:] = titles
                    except Exception:
                        pass

                page.on("response", lambda r: json_tasks.append(asyncio.ensure_future(_read_json(r))))
                resp = await page.goto(url, wait_until="domcontentloaded",
                                       timeout=int(self.cfg.request_timeout * 1000) + 10000)
                try:
                    await page.wait_for_load_state("networkidle", timeout=6000)
                except Exception:
                    pass
                # Many sites load job widgets and footers only when scrolled into view
                try:
                    for _ in range(4):
                        await page.mouse.wheel(0, 2500)
                        await page.wait_for_timeout(350)
                    await page.wait_for_load_state("networkidle", timeout=3000)
                except Exception:
                    pass
                html = await page.content()
                # iframes (embedded job boards) are often where the jobs are: keep their address and their links
                from html import escape as _esc

                for fr in page.frames[1:6]:
                    try:
                        try:  # embedded widgets can still be loading (slower machines): give them a moment
                            await fr.wait_for_load_state("domcontentloaded", timeout=4000)
                            await fr.wait_for_load_state("networkidle", timeout=2000)
                        except Exception:
                            pass
                        if fr.url and fr.url.startswith("http"):
                            html += f'\n<iframe src="{_esc(fr.url)}"></iframe>'
                            links = await fr.eval_on_selector_all(
                                "a[href]", "els => els.slice(0, 400).map(e => [e.href, (e.innerText || '').trim()"
                                           ".slice(0, 120)])")
                            html += "<div data-frame>" + "".join(
                                f'<a href="{_esc(h)}">{_esc(t)}</a>' for h, t in links if h.startswith("http")) + "</div>"
                    except Exception:
                        pass
                if json_tasks:
                    try:
                        await asyncio.wait_for(asyncio.gather(*json_tasks, return_exceptions=True), timeout=5)
                    except Exception:
                        pass
                # Job boards fetched by script (e.g. api.lever.co, boards-api.greenhouse.io) leave
                # no trace in the DOM; keep their URLs so ATS detection can see them.
                from .ats import find_ats_urls

                ats_calls = {u for r in seen_requests for u in find_ats_urls(r)}
                if ats_calls:
                    html += "\n<!-- network: " + " ".join(sorted(ats_calls)) + " -->"
                status = resp.status if resp else 200
                return Page(url, page.url, status, html, rendered=True, api_jobs=list(api_jobs))
            except Exception as e:
                return Page(url, url, 0, "", error=f"browser: {type(e).__name__}: {e}"[:300], rendered=True)
            finally:
                await ctx.close()

    async def close(self) -> None:
        try:
            if self._browser:
                await self._browser.close()
            if self._pw:
                await self._pw.stop()
        except Exception:
            pass
