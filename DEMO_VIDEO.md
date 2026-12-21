# Demo video outline (about 4 minutes)

1. **The problem (20s).** LinkedIn job → the company's own job list. Show the brief's example.
2. **Live single run (60s).** Web app → paste the Harvey URL → walk through the live steps:
   company from LinkedIn, website from the company page, homepage, Careers link, Ashby board,
   job count from Ashby's API.
3. **The 20 random URLs (90s).** Terminal: `python scripts/sample_linkedin_urls.py` then
   `python -m jobsource.eval data/test_urls.txt`. Scroll the live output, then open `report.md`:
   success rate, how each was found, where the failures stopped. Click 3–4 of the found links to
   show they really are job lists (one ATS board, one self-hosted page).
4. **How it stays generic (45s).** The diagram in the README: ATS detection (any URL on ~30 job
   boards maps to the board root), link scoring in a dozen languages, guessed paths + sitemap,
   headless browser only when needed, LLM web agent last, apply-link and ATS fallbacks.
5. **One failure, honestly (20s).** Open a failed row and its trace: what stopped it and what
   would fix it.
6. **Deployed site (15s).** Batch tab on the deployed URL, so they can paste their 10 URLs.
