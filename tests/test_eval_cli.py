"""Runs the eval command end to end (URL file in, report out) on the fake web."""
from contextlib import asynccontextmanager

from jobsource import eval as ev
from jobsource.pipeline import JobSourceAgent
from tests.test_app import fake_agent


def test_eval_command(tmp_path, monkeypatch, capsys):
    @asynccontextmanager
    async def fake_session(cfg=None):
        yield fake_agent()

    monkeypatch.setattr(ev, "agent_session", fake_session)
    urls = tmp_path / "urls.txt"
    urls.write_text("https://www.linkedin.com/jobs/view/4427787182/  # Harvey\n"
                    "# a comment line\n"
                    "https://www.linkedin.com/jobs/view/4999999999/\n")
    expected = tmp_path / "expected.csv"
    expected.write_text("linkedin_url,expected_url\n"
                        "https://www.linkedin.com/jobs/view/4427787182/,https://jobs.ashbyhq.com/harvey?utm_source=58AzKxpoq0\n")
    monkeypatch.setattr("sys.argv", ["eval", str(urls), "--out", str(tmp_path / "out"), "--expected", str(expected)])
    ev.main()
    out = capsys.readouterr().out
    assert "Success rate: 1/2 = 50%" in out and "[matches expected]" in out
    report = next((tmp_path / "out").glob("*/report.md")).read_text()
    assert "Matches known correct answers: 1/1" in report
