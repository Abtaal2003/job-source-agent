# Job Source Agent: evaluation report

**Success rate: 14/20 = 70%** (verified job list page found)

- Partial (careers page found, job list not confirmed): 4
- LinkedIn step (company identified): 20/20
- Company website found: 20/20
- Average time per URL: 22.4s
- How successes were found: {'crawl_ats': 5, 'crawl_list': 5, 'guess_ats': 1, 'ats_slug_probe': 1, 'homepage_ats': 2}
- Job boards: {'teamtailor': 1, 'self-hosted': 5, 'smartrecruiters': 1, 'ashby': 2, 'successfactors': 1, 'greenhouse': 1, 'workday': 1, 'workable': 1, 'oracle': 1}
- Where failures stopped: {'careers': 6}

| # | Company | Job list page | Status | Method | Jobs | Time |
|---|---|---|---|---|---|---|
| 1 | Tutus Data | https://cresiliens.teamtailor.com/jobs | success | crawl_ats | 16 | 12.7s |
| 2 | Evoluir - Pessoas e Resultados | https://evoluirassessoria.kretos.cc/ | success | crawl_list |  | 29.56s |
| 3 | Ascent | https://www.ascent-store.com/pages/careers | partial | crawl_careers_page |  | 29.99s |
| 4 | RWWA | https://careers.smartrecruiters.com/RWWA | success | guess_ats | 4 | 10.5s |
| 5 | InnoCellence | https://innocellence.com/careers | partial | crawl_careers_page |  | 10.36s |
| 6 | Silver Hills | https://jobs.ashbyhq.com/silver | success | ats_slug_probe | 38 | 10.13s |
| 7 | Alstom | https://career5.successfactors.eu/career?company=ALSTOM | success | crawl_ats |  | 27.18s |
| 8 | Vivecti Group | https://vivecti-group.com/unternehmen/karriere | success | crawl_list |  | 18.25s |
| 9 | Capco | https://job-boards.greenhouse.io/capco | success | crawl_ats | 661 | 14.06s |
| 10 | Bigblue | https://www.bigblue.uk.com/jobs/ | success | crawl_list |  | 14.85s |
| 11 | DHL Express | no careers page found | failed |  |  | 82.29s |
| 12 | Intelligent Employment | https://jobs.intelligentemployment.com/ | success | crawl_list |  | 21.7s |
| 13 | Schneider Electric | https://www.se.com/ww/en/about-us/careers/overview/ | partial | crawl_careers_page |  | 61.85s |
| 14 | Laboratoires Pierre Fabre | https://pierrefabre.wd3.myworkdayjobs.com/External_Career_Site | success | homepage_ats |  | 10.42s |
| 15 | J BIL | https://www.jbil.se/jobb/ | partial | crawl_careers_page |  | 25.06s |
| 16 | Airbnb | https://careers.airbnb.com/positions/ | success | crawl_list |  | 25.25s |
| 17 | CleanStart | no careers page found | failed |  |  | 13.77s |
| 18 | Taktile | https://jobs.ashbyhq.com/taktile | success | crawl_ats | 46 | 5.03s |
| 19 | Whiteshield | https://apply.workable.com/whiteshield/ | success | crawl_ats |  | 8.75s |
| 20 | American Bureau of Shipping (ABS) | https://hbbq.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1 | success | homepage_ats |  | 16.57s |
