"""A small fake internet for offline tests: URL -> (status, html), plus JSON APIs."""
from __future__ import annotations

from jobsource.fetch import Page, normalize_url


def _key(url: str) -> str:
    return normalize_url(url).rstrip("/")


class FakeWeb:
    def __init__(self, pages: dict[str, object], json: dict[str, object] | None = None,
                 redirects: dict[str, str] | None = None) -> None:
        self.pages = {_key(k): v for k, v in pages.items()}
        self.json = {k.rstrip("/"): v for k, v in (json or {}).items()}
        self.redirects = {_key(k): v for k, v in (redirects or {}).items()}
        self.requested: list[str] = []
        self.json_requested: list[str] = []

    async def get(self, url: str, render: bool | None = None) -> Page:
        self.requested.append(url)
        k = _key(url)
        final = url
        if k in self.redirects:
            final = self.redirects[k]
            k = _key(final)
        if k not in self.pages:
            # strip the query string as a second chance (tracking params etc.)
            k2 = k.split("?")[0].rstrip("/")
            if k2 not in self.pages:
                return Page(url, final, 404, "<html><title>Not found</title></html>")
            k = k2
        v = self.pages[k]
        if isinstance(v, tuple):
            status, html = v
        else:
            status, html = 200, v
        if status == 0:
            return Page(url, final, 0, "", error="ConnectError: unreachable")
        return Page(url, final, status, html)

    async def get_json(self, url: str):
        self.json_requested.append(url)
        k = url.rstrip("/")
        if k in self.json:
            return 200, self.json[k]
        k2 = k.split("?")[0].rstrip("/")
        if k2 in self.json:
            return 200, self.json[k2]
        return 404, None

    async def close(self) -> None:
        pass


def li_job(company: str, company_slug: str | None, title: str, apply_url: str = "") -> str:
    from urllib.parse import quote

    org = (f'<a class="topcard__org-name-link topcard__flavor--black-link" '
           f'href="https://www.linkedin.com/company/{company_slug}?trk=public_jobs_topcard-org-name" '
           f'data-tracking-control-name="public_jobs_topcard-org-name">{company}</a>'
           if company_slug else f'<span class="topcard__flavor">{company}</span>')
    apply = ""
    if apply_url:
        apply = (f'<code id="applyUrl" style="display: none"><!--"https://www.linkedin.com/jobs/view/externalApply/'
                 f'4000000001?url={quote(apply_url, safe="").replace(".", "%2E")}&amp;urlHash=AbCd"--></code>')
    return f"""<!DOCTYPE html><html><head><title>{company} hiring {title} | LinkedIn</title>
<meta property="og:title" content="{company} hiring {title} in Somewhere | LinkedIn"></head>
<body><section class="top-card-layout"><div class="top-card-layout__entity-info">
<h2 class="top-card-layout__title font-sans topcard__title">{title}</h2>
<h4 class="top-card-layout__second-subline"><span class="topcard__flavor">{org}</span></h4>
</div>{apply}</section><div class="description__text">We are hiring.</div></body></html>"""


def li_company(website: str | None) -> str:
    from urllib.parse import quote

    site = ""
    if website:
        site = (f'<div data-test-id="about-us__website" class="mb-2"><dt>Website</dt><dd>'
                f'<a href="https://www.linkedin.com/redir/redirect?url={quote(website, safe="")}&amp;urlhash=x'
                f'&amp;trk=about_website" data-tracking-control-name="about_website">{website}</a></dd></div>')
    return f"""<html><head><title>Company | LinkedIn</title></head><body>
<section class="core-section-container"><h2>About us</h2><dl>{site}
<div data-test-id="about-us__industry"><dt>Industry</dt><dd>Software</dd></div></dl></section></body></html>"""


def site(title: str, body: str, nav: str = "", footer: str = "", head: str = "") -> str:
    return (f"<!DOCTYPE html><html><head><title>{title}</title>{head}</head><body>"
            f"<header><nav>{nav}</nav></header><main><h1>{title}</h1>{body}</main>"
            f"<footer>{footer}</footer></body></html>")
