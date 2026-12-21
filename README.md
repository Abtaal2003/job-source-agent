# LinkedIn Job Source Agent

Give it a LinkedIn job posting URL. It finds the company, the company's website, its careers
page, and finally the **page that lists all of the company's open jobs**: on the company's own site,
or on the job board (ATS) it uses.

```
https://www.linkedin.com/jobs/view/4427787182/
  -> Harvey -> https://www.harvey.ai -> /careers -> https://jobs.ashbyhq.com/harvey   (Ashby, N open jobs)
```

Jobnova take-home, Part 2.

**Live demo:** https://job-source-agent-6le4.onrender.com (single URL or a batch of up to 10).
It runs on Render's free plan, so read [the deployed version](#the-deployed-version) before judging it:
the first request after idle takes about a minute, and it works without the headless browser.

---

## Quick start

With [uv](https://docs.astral.sh/uv/) (uses `pyproject.toml` + `uv.lock`):

```bash
uv sync                                                 # creates .venv with everything, incl. pytest
uv run playwright install chromium                      # headless browser for JS-heavy sites
uv run python -m jobsource https://www.linkedin.com/jobs/view/4427787182/
uv run pytest -q
```

Or with plain pip:

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
playwright install chromium                             # headless browser for JS-heavy sites

# one URL, with a live step-by-step trace
python -m jobsource https://www.linkedin.com/jobs/view/4427787182/

# the web app (single URL + batch test with success rate)
uvicorn app.main:app --port 8000                        # open http://localhost:8000

# tests (offline, no network needed)
pytest -q
```

An LLM key is optional. Without one, the rule-based agent and all fallbacks still run; with one,
an LLM web agent takes over on the sites the rules can't crack. Copy `.env.example` to `.env`
and set `ANTHROPIC_API_KEY` (or any OpenAI-compatible key, see the file).

> The brief's example posting (4427787182) has since been removed from LinkedIn (it returns HTTP 404).
> To demo the same case, get a live Harvey job with `python scripts/sample_linkedin_urls.py --company Harvey`.

## The 20-URL evaluation

```bash
# 1. pick 20 random LinkedIn jobs (one per company, mixed roles and countries)
python scripts/sample_linkedin_urls.py --n 20 --out data/test_urls.txt

# 2. run the agent on all of them and get the success rate
python -m jobsource.eval data/test_urls.txt
```

The eval prints one line per URL as it finishes and writes `results/<timestamp>/`:

* `report.md`: success rate, where failures stopped, and a table of every URL
* `results.csv`: one row per URL (with an empty `manual_check` column for spot-checking)
* `results.json`: everything, including each run's full step trace

**What counts as a success:** the agent returned a job list page *and verified it*. For a job board,
the board's own public API reports the open-job count (Greenhouse, Lever, Ashby, Workable,
Recruitee, SmartRecruiters) or the board page loads (Workday, Teamtailor, Personio, ...). For a
self-hosted page, it must link to several individual job ads. "Partial" means a careers page was
found but no job list could be confirmed on it. These count as failures in the success rate.

`data/expected.csv` holds known correct answers (the Harvey example from the brief). The eval
compares against it when a URL is in there, treating `jobs.ashbyhq.com/harvey` and
`jobs.ashbyhq.com/harvey?utm_source=...` as the same board.

## Results

Each row is a separate set of 20 random LinkedIn job postings (one per company, mixed countries and roles),
run on the same day (21 Dec 2026). "Verified" means the agent confirmed the job list automatically (the job board's
API, or links to several job ads on the page).

| Run | Set | Verified | Notes |
|---|---|---|---|
| Tuning | `data/test_urls.txt` | 15/20 (75%) | used to develop the agent, so not an unbiased measure |
| Held-out 1 | `data/final_urls.txt` | 14/20 (70%) | first unseen set |
| Held-out 2 | `data/final2_urls.txt` | 9/20 (45%) | many large enterprise portals; exposed generic gaps (unknown job boards, parked domains, slow JS sites), which were then fixed |
| Held-out 3 | `data/final3_urls.txt` | 16/20 (80%) | after those fixes; manual check 14–15/20 right |
| Held-out 4 | `data/final4_urls.txt` | 14/20 (70%) | careers page reached 18/20; manual check 13/20 right; exposed 3 bugs, fixed afterwards |
| Held-out 5 (40 URLs) | `data/final_40_urls.txt` | 30/40 (75%) | careers page reached 34/40 (85%); manual check 24–26/40 right; 4 false successes from bugs, fixed afterwards |
| **Same 40 URLs, final code** | `data/final_40_urls.txt` | **29/40 (72%)** | careers page reached 33/40 (82%); manual check 27–28/40 right (68–70%); no earlier-correct company lost |

Every run's report, CSV, full per-URL traces and terminal output are in [`evaluation/`](evaluation/).

**Manual check of the final run.** Every result of the final 40-URL run was opened by hand
([`manual_check.md`](evaluation/7-final40-fixed-20261221-181137/manual_check.md)): 27 of the 29 verified answers are
clearly right, 1 is a sub-list of the right site (Goodstart: traineeships rather than all jobs) and 1 is wrong
(Simplicity: a single apprenticeship ad taken for the list). So **27–28/40 (68–70%) correct**, and the agent reached
the right careers page for 33/40. Of the 11 non-successes: 3 companies had no usable website on LinkedIn and none
was found another way, 4 sites had no careers link it could follow (two are recruitment agencies), and 4 were careers pages
whose job lists it reached but couldn't confirm.

Why the runs vary: with 20 URLs, one set can easily be 20+ points away from another, depending on how many large
enterprise portals (heavy JavaScript, custom job systems) it contains. In the final run the agent identified the company
on LinkedIn for 40/40 postings and found the company website for 37/40.

So nearly all failures are in the last step, on careers sites that load their job list with JavaScript widgets the rules can't see. That is where the optional
LLM web agent (set `ANTHROPIC_API_KEY`) is meant to help.

## How it works

```
LinkedIn job URL
  │  1. public job page (no login): company name, company LinkedIn page (+ external apply link if shown)
  ▼
Company website
  │  LinkedIn company page "Website" (http, country page, headless browser)  →  else apply-link domain
  │  →  else likely domains from the name + LinkedIn country (af-selection, uk → afselection.co.uk)
  │  →  else web search (DuckDuckGo, DuckDuckGo Lite, Bing)  →  else LLM guess
  │  (every fallback candidate is loaded and checked against the company name)
  ▼
Careers page → job list page          (jobsource/careers.py)
  │  best-first crawl of the company's site, max 10 pages:
  │   • every page is scanned for job-board URLs: links, iframes, embed scripts, JSON in the HTML,
  │     and network calls when rendered. ~30 ATSs are recognised, and any job URL on one
  │     (a single job, an embed, an API call) maps to the company's board root.
  │   • links are scored: "Careers / Jobs / Join us / Open positions" in a dozen languages, in the
  │     text and in the URL path, careers.* subdomains; blog posts, social links, privacy etc. score low
  │   • self-hosted lists are recognised by many links to individual job ads
  │   • nothing convincing? try /careers, /jobs, careers.<domain>, … and sitemap.xml
  │   • JS-only sites: a headless browser renders the page (only when plain HTTP gets an app
  │     shell or a bot wall), and careers pages are re-rendered once to catch JS-loaded jobs
  │   • still stuck: the LLM web agent reads the page and chooses what to click (max 5 steps)
  ▼
Fallbacks: the ATS behind LinkedIn's apply button → ATS boards probed under the company's name
```

Why rules first and the LLM last: most companies use one of a few dozen job boards with fixed URL
shapes, so detecting those is fast, free and exact. The LLM is kept for the odd sites, where
judgment beats rules. Its choice is still checked by the same job-list test before it counts.

### Project layout

| Path | What it does |
|---|---|
| `jobsource/linkedin.py` | Job id parsing, public job page and company page parsing |
| `jobsource/website.py` | Website fallbacks and company-name matching |
| `jobsource/careers.py` | The crawler: link scoring, guesses, sitemap, LLM agent hand-off |
| `jobsource/ats.py` | ATS registry: any ATS URL → the company's board root |
| `jobsource/verify.py` | Job-list detection, ATS API job counts, ATS slug probing |
| `jobsource/fetch.py` | HTTP fetching with a headless-browser fallback (Playwright) |
| `jobsource/llm.py` | Anthropic or OpenAI-compatible client (plain HTTP) |
| `jobsource/pipeline.py` | Ties the steps together, with a step trace for the UI |
| `jobsource/eval.py` | Batch evaluation and report |
| `app/` | FastAPI app + single-page UI (live trace over Server-Sent Events, batch mode) |
| `scripts/sample_linkedin_urls.py` | Random LinkedIn job URLs for testing |
| `tests/` | 86 offline tests: 34 end-to-end scenarios (most copied from real sites in the evaluation) on a fake web, the eval command, the API, unit tests, and real-browser tests on local JS sites (also run by GitHub Actions in `.github/workflows/tests.yml`) |

## Deploying (for the "deployed website URL")

The `Dockerfile` runs the web app (FastAPI + uvicorn) with Chromium included and listens on `$PORT`.

### The deployed version

The live demo runs on **Render's free plan** (0.1 CPU, 512 MB RAM), deployed straight from this repo
with the Dockerfile and one environment variable, `USE_BROWSER=never`. Compared with running it locally:

* **No headless browser.** 512 MB isn't enough for Chromium, so pages that load their jobs with
  JavaScript can only be read through the links and job-board URLs in their HTML. Example: for the
  Harvey job it returns `harvey.ai/careers` (marked "careers page found, job list not confirmed"),
  while the local version also reads the 300+ jobs the page loads and reports the Ashby board.
  Supercell and Epidemic Sound, for example, are fully verified on the deployed version too.
* **LinkedIn sometimes blocks cloud servers.** It occasionally answers Render's IPs with HTTP 999
  for company pages. The agent then falls back to guessing and searching for the website, which is
  less reliable. Setting `LINKEDIN_PROXY_URL` to a residential proxy avoids this.
* **Cold starts.** Free services sleep after 15 minutes without traffic; the first request wakes it
  (about a minute).

The evaluation results above were all produced with the full version on a home connection.

### Deploying your own copy

* **Render:** New → Web Service → this repo → language Docker → set `USE_BROWSER=never` on the free
  plan, or leave it at `auto` on a plan with at least 1 GB of RAM.
* **Railway / Fly.io / any Docker host:** same Dockerfile; they set `PORT` themselves.
* **Hugging Face Spaces** (Docker SDK, now a paid feature): add this block at the top of the Space's
  README, then push the repo to the Space:

```yaml
---
title: Job Source Agent
sdk: docker
app_port: 7860
---
```

`ANTHROPIC_API_KEY` is optional everywhere (it enables the last-resort LLM step).

## Settings

All optional, via environment variables or `.env` (see `.env.example`): `USE_BROWSER`
(`auto`/`always`/`never`), `MAX_PAGES`, `MAX_DEPTH`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`,
`ANTHROPIC_API_KEY`, `LLM_API_KEY`, `LINKEDIN_PROXY_URL`, `SCRAPE_PROXY_URL`,
`USE_SEARCH_FALLBACK`, `USE_ATS_PROBE`.

## Limits and honest notes

* Uses LinkedIn's public, logged-out pages only, with a polite delay between LinkedIn requests.
  No login, no cookies.
* The LinkedIn selectors (`a.topcard__org-name-link` on the guest job endpoint,
  `[data-test-id="about-us__website"]` on the company page, `base-search-card` in search results)
  were cross-checked in Dec 2026 against three maintained open-source scrapers (JobSpy,
  linkedin-mcp-search, open-web-unlocker), and each has fallbacks (JSON-LD, og:title, any company link).
* LinkedIn often answers logged-out requests for *company* pages with HTTP 999, even from home
  connections, which is why the website step has several fallbacks. `scripts/diagnose.py <job url>`
  shows what each service returns on your connection.
* LinkedIn stopped showing the external apply link to logged-out visitors in 2026 (JobSpy removed
  its parser for the same reason), so the apply-link fallbacks only help on the jobs that still have it.
* The ATS slug probe (last resort) only accepts a board under the company's name if the LinkedIn job's
  title is on that board, because short names like "enterprise" or "harvey" are shared by many companies.
* Sites behind aggressive bot protection may still fail even with the headless browser.
