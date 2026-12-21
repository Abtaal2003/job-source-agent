"""Real fetcher + headless browser on a local JavaScript-rendered site (skipped if no browser)."""
import asyncio
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

from jobsource.careers import CareersFinder
from jobsource.config import Settings
from jobsource.fetch import HttpWeb
from jobsource.trace import Tracer

SITE = Path(__file__).parent / "spa_site"


@pytest.fixture(scope="module")
def server():
    os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
    os.environ.setdefault("no_proxy", "127.0.0.1,localhost")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def test_spa_needs_browser(server):
    async def go():
        cfg = Settings()
        cfg.browser_channel = os.getenv("BROWSER_CHANNEL") or cfg.browser_channel
        web = HttpWeb(cfg)
        try:
            plain = await web._http(server)
            assert plain.ok and plain.looks_thin  # the app shell has no links before JS runs
            res = await CareersFinder(web, Tracer(), None, cfg).find(server, "Lumen Analytics")
            if web.browser and web.browser.available is False:
                pytest.skip("no headless browser installed (run: playwright install chromium)")
            return res
        finally:
            await web.close()

    res = asyncio.run(go())
    assert res.status == "found" and res.url.endswith("/jobs/") and res.method == "crawl_list"


JS_SITE = Path(__file__).parent / "js_jobs_site"


@pytest.fixture(scope="module")
def js_server():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(JS_SITE))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def test_careers_page_with_js_loaded_jobs(js_server):
    async def go():
        cfg = Settings()
        cfg.browser_channel = os.getenv("BROWSER_CHANNEL") or cfg.browser_channel
        web = HttpWeb(cfg)
        try:
            res = await CareersFinder(web, Tracer(), None, cfg).find(js_server, "Orbit Freight")
            if web.browser and web.browser.available is False:
                pytest.skip("no headless browser installed")
            return res
        finally:
            await web.close()

    res = asyncio.run(go())
    assert res.status == "found" and res.url.endswith("/careers/") and res.method == "crawl_list"


def _serve(directory):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def _find(url, company, title=""):
    async def go():
        cfg = Settings()
        cfg.browser_channel = os.getenv("BROWSER_CHANNEL") or cfg.browser_channel
        web = HttpWeb(cfg)
        try:
            res = await CareersFinder(web, Tracer(), None, cfg).find(url, company, title)
            if web.browser and web.browser.available is False:
                pytest.skip("no headless browser installed")
            return res
        finally:
            await web.close()
    return asyncio.run(go())


def test_jobs_drawn_from_the_pages_own_api(server):  # `server` fixture sets NO_PROXY for localhost
    srv, url = _serve(Path(__file__).parent / "api_jobs_site")
    try:
        res = _find(url, "Nordlys Robotics", "Data Analyst - Fleet")
    finally:
        srv.shutdown()
    assert res.status == "found" and res.url.endswith("/careers/"), res
    assert "4 jobs in the data the page loads" in res.note and "LinkedIn job is listed here" in res.note


def test_jobs_inside_an_iframe_widget(server):
    srv, url = _serve(Path(__file__).parent / "iframe_site")
    try:
        res = _find(url, "Fjord Freight")
    finally:
        srv.shutdown()
    assert res.status == "found" and res.url.endswith("/careers/"), res
