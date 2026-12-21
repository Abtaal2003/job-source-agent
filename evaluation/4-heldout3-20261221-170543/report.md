# Job Source Agent: evaluation report

**Success rate: 16/20 = 80%** (verified job list page found)

- Partial (careers page found, job list not confirmed): 2
- LinkedIn step (company identified): 19/20
- Company website found: 19/20
- Average time per URL: 22.3s
- How successes were found: {'homepage_ats': 3, 'crawl_ats': 5, 'crawl_list': 7, 'ats_slug_probe': 1}
- Job boards: {'workable': 1, 'recruitee': 2, 'self-hosted': 7, 'ashby': 1, 'workday': 1, 'greenhouse': 2, 'ukg': 1, 'oracle': 1}
- Where failures stopped: {'linkedin': 1, 'careers': 3}

| # | Company | Job list page | Status | Method | Jobs | Time |
|---|---|---|---|---|---|---|
| 1 | ? | LinkedIn blocked/unavailable: HTTP 429 (https://www.linkedin.com/jobs/view/45029 | failed |  |  | 31.45s |
| 2 | Love2shop | homepage unreachable (blocked or down) | failed |  |  | 26.58s |
| 3 | LSH Auto UK Limited | https://apply.workable.com/lsh-auto-1/ | success | homepage_ats | 43 | 29.56s |
| 4 | Avant Arte | https://avantarte.recruitee.com/ | success | crawl_ats | 12 | 15.7s |
| 5 | SSENSE | https://careers.ssense.com/ | success | crawl_list |  | 31.84s |
| 6 | Grid Dynamics | https://www.griddynamics.com/careers | success | crawl_list |  | 37.97s |
| 7 | LVIS | https://lviscorp.com/en/careers/ | success | crawl_list |  | 20.96s |
| 8 | Shopee | https://careers.shopee.sg/jobs | partial | crawl_careers_page |  | 42.6s |
| 9 | HelloFresh | https://careers.hellofresh.com/global/en | success | crawl_list |  | 50.47s |
| 10 | Sentient Foundation | https://jobs.ashbyhq.com/sentient-foundation | success | homepage_ats | 1 | 15.96s |
| 11 | Sprints & Sneakers | Growth Marketing Agency | Bcorp | https://careers-analytics.recruitee.com/ | success | crawl_ats |  | 9.13s |
| 12 | Cloud Imperium Games Montreal | https://cloudimperiumgames.wd503.myworkdayjobs.com/CIG_Global_Careers | success | crawl_ats |  | 8.4s |
| 13 | Veeva Systems | https://careers.veeva.com/job-search-results/?search=&remote=false&ts=&regions=&office_locations= | success | crawl_list |  | 19.34s |
| 14 | Scandit | https://job-boards.greenhouse.io/scandit | success | ats_slug_probe | 12 | 18.84s |
| 15 | Aimo | https://career.aimopark.se/jobs | success | crawl_list |  | 4.99s |
| 16 | PLASKOLITE | https://recruiting.ultipro.com/PLA1018PSK/JobBoard/1288925e-295c-4ebf-9900-53a08aba4bef | success | crawl_ats |  | 12.24s |
| 17 | MDA Space | https://mda.space/careers | partial | crawl_careers_page |  | 29.8s |
| 18 | Xebia | https://job-boards.greenhouse.io/xebiaapac | success | crawl_ats | 1 | 15.01s |
| 19 | JPMorganChase | https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001 | success | homepage_ats |  | 13.64s |
| 20 | Codefield | https://codefield.nl/vacatures | success | crawl_list |  | 10.91s |
