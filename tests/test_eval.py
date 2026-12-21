from pathlib import Path

from jobsource.eval import same_target, write_report
from jobsource.pipeline import Result


def test_same_target():
    assert same_target("https://jobs.ashbyhq.com/harvey", "https://jobs.ashbyhq.com/harvey?utm_source=58AzKxpoq0")
    assert same_target("https://www.acme.com/careers/", "https://acme.com/careers")
    assert not same_target("https://jobs.lever.co/a", "https://jobs.lever.co/b")


def test_write_report(tmp_path: Path):
    rs = [Result("u1", company_name="A", job_list_url="https://jobs.lever.co/a", status="success", method="crawl_ats", ats="lever"),
          Result("u2", company_name="B", status="partial", failed_stage="careers", job_list_url="https://b.com/careers"),
          Result("u3", status="failed", failed_stage="linkedin", note="blocked")]
    s = write_report(rs, tmp_path, {"u1": "https://jobs.lever.co/a/"})
    assert s["success"] == 1 and s["total"] == 3 and s["expected_matched"] == 1
    assert "1/3 = 33%" in (tmp_path / "report.md").read_text()
    assert (tmp_path / "results.csv").read_text().count("\n") == 4
