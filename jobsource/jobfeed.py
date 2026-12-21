"""Recognising job data in the JSON a careers page downloads.

Modern careers pages are often apps: the page calls its own API (or the ATS's) and draws the jobs with
JavaScript, sometimes as cards without real links. The headless browser records those JSON responses, and this
module finds a list of jobs inside them: an array of objects that have a title-like field (title, jobTitle,
name, ...) plus job-like fields (location, department, id, url, posted date ...), where the titles look like roles.
"""
from __future__ import annotations

from typing import Any

TITLE_KEYS = ("title", "jobTitle", "job_title", "jobtitle", "positionName", "position", "postingTitle",
              "requisitionTitle", "displayName", "name", "text", "jobName", "job_name", "vacancyTitle", "roleTitle")
JOB_HINT_KEYS = ("location", "locations", "city", "country", "department", "team", "category", "function",
                 "employment", "employmenttype", "jobtype", "remote", "workplace", "posted", "publish", "created",
                 "updated", "apply", "applyurl", "url", "absolute_url", "hostedurl", "jobid", "job_id", "reqid",
                 "requisition", "id", "slug", "salary", "seniority", "level", "office")


def _title_of(d: dict) -> str:
    for k in TITLE_KEYS:
        v = d.get(k)
        if isinstance(v, str) and 3 <= len(v.strip()) <= 140:
            return v.strip()
        if isinstance(v, dict):  # e.g. {"title": {"en": "..."}}
            for vv in v.values():
                if isinstance(vv, str) and 3 <= len(vv.strip()) <= 140:
                    return vv.strip()
    return ""


def _looks_like_job(d: dict) -> bool:
    keys = {k.lower().replace("_", "").replace("-", "") for k in d}
    hints = {h.replace("_", "") for h in JOB_HINT_KEYS}
    return len(keys & hints) >= 1


def job_titles_from_json(data: Any, max_depth: int = 7) -> list[str]:
    """Titles of the best job-like list found anywhere in `data`, or []."""
    from .verify import ROLE_WORDS

    best: list[str] = []

    def walk(node: Any, depth: int) -> None:
        nonlocal best
        if depth > max_depth:
            return
        if isinstance(node, list):
            dicts = [x for x in node[:2000] if isinstance(x, dict)]
            if len(dicts) >= 2:
                titled = [(d, _title_of(d)) for d in dicts]
                titles = [t for d, t in titled if t and _looks_like_job(d)]
                if len(titles) >= 2:
                    roleish = sum(1 for t in titles if ROLE_WORDS.search(t))
                    if roleish >= max(2, int(0.35 * len(titles))) and len(titles) > len(best):
                        best = titles
            for x in node[:200]:
                walk(x, depth + 1)
        elif isinstance(node, dict):
            for v in list(node.values())[:200]:
                walk(v, depth + 1)

    walk(data, 0)
    return best[:1000]
