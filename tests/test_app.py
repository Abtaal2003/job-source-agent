"""The web app's API, with the agent pointed at the fake internet."""
import json

from fastapi.testclient import TestClient

from app import main
from jobsource.pipeline import JobSourceAgent
from tests.fakeweb import FakeWeb, li_company, li_job, site
from tests.test_pipeline import COMPANY, GUEST, cfg


def fake_agent():
    web = FakeWeb(
        {
            GUEST.format(4427787182): li_job("Harvey", "harvey-ai", "Engineer"),
            COMPANY.format("harvey-ai"): li_company("https://www.harvey.ai"),
            "https://www.harvey.ai/": site("Harvey", "", nav='<a href="/careers">Careers</a>'),
            "https://www.harvey.ai/careers": site("Careers", '<a href="https://jobs.ashbyhq.com/harvey">Open roles</a>'),
        },
        json={"https://api.ashbyhq.com/posting-api/job-board/harvey": {"jobs": [{}, {}]}},
    )
    return JobSourceAgent(web, None, cfg())


def test_api_resolve_stream_batch():
    with TestClient(main.app) as c:
        main.state["agent"] = fake_agent()
        assert c.get("/health").json()["ok"]
        assert "Job Source Agent" in c.get("/").text

        r = c.get("/api/resolve", params={"url": "https://www.linkedin.com/jobs/view/4427787182/"}).json()
        assert r["status"] == "success" and r["job_list_url"] == "https://jobs.ashbyhq.com/harvey"

        assert c.get("/api/resolve", params={"url": "https://example.com"}).status_code == 400

        with c.stream("GET", "/api/stream", params={"url": "https://www.linkedin.com/jobs/view/4427787182/"}) as s:
            body = "".join(s.iter_text())
        events = [l for l in body.splitlines() if l.startswith("event:")]
        assert "event: step" in events and events[-1] == "event: result"
        last = json.loads(body.strip().splitlines()[-1].removeprefix("data: "))
        assert last["job_list_url"] == "https://jobs.ashbyhq.com/harvey"

        b = c.post("/api/batch", json={"urls": ["https://www.linkedin.com/jobs/view/4427787182/",
                                                "https://www.linkedin.com/jobs/view/4999999999/"]}).json()
        assert b["total"] == 2 and b["success"] == 1 and b["success_rate"] == 0.5
