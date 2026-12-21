# Job Source Agent: evaluation report

**Success rate: 17/20 = 85%** (verified job list page found)

- Partial (careers page found, job list not confirmed): 1
- LinkedIn step (company identified): 20/20
- Company website found: 20/20
- Average time per URL: 21.3s
- How successes were found: {'crawl_ats': 8, 'crawl_list': 7, 'ats_slug_probe': 1, 'homepage_ats': 1}
- Job boards: {'ashby': 1, 'greenhouse': 4, 'self-hosted': 7, 'recruitee': 1, 'workday': 3, 'adp': 1}
- Where failures stopped: {'careers': 3}

| # | Company | Job list page | Status | Method | Jobs | Time |
|---|---|---|---|---|---|---|
| 1 | CorePlan | https://jobs.ashbyhq.com/coreplan | success | crawl_ats | 10 | 11.06s |
| 2 | QHeat | no careers page found | failed |  |  | 23.32s |
| 3 | Scopely | https://job-boards.greenhouse.io/scopely | success | crawl_ats | 155 | 26.69s |
| 4 | Stellar Recruitment | https://www.stellarrecruitment.com/job-results#/ | success | crawl_list |  | 39.27s |
| 5 | Mentimeter | https://job-boards.eu.greenhouse.io/mentimeter | success | crawl_ats | 16 | 16.08s |
| 6 | Henderson Scott | https://www.hendersonscott.co.uk/work-for-us/ | success | crawl_list |  | 36.59s |
| 7 | Aimo | https://career.aimopark.se/jobs | success | crawl_list |  | 12.2s |
| 8 | RELEX Solutions | https://www.relexsolutions.com/careers/ | success | crawl_list |  | 19.95s |
| 9 | WaarneemApp | https://info.waarneemapp.nl/jobs | success | crawl_list |  | 22.08s |
| 10 | Enterprise Solutions from Michael Page | https://enterprise.recruitee.com/ | success | ats_slug_probe | 8 | 25.28s |
| 11 | The Arcticom Group | https://thearcticomgroup.com/careers/ | partial | crawl_careers_page |  | 46.05s |
| 12 | Fin | https://job-boards.greenhouse.io/intercom | success | crawl_ats | 158 | 11.87s |
| 13 | Cambia Health Solutions | https://cambiahealth.wd504.myworkdayjobs.com/External | success | crawl_ats |  | 9.59s |
| 14 | U.S. Bank | https://usbank.wd1.myworkdayjobs.com/US_Bank_Careers | success | crawl_ats |  | 12.58s |
| 15 | Qvantum Sverige | no careers page found | failed |  |  | 22.56s |
| 16 | North Mississippi Health Services | https://nmhs.wd108.myworkdayjobs.com/NMHS | success | homepage_ats |  | 11.71s |
| 17 | Amazon Web Services (AWS) | https://atoz.amazon/en-us/jobs/teams/amazon-web-services#origurl=https%3A%2F%2Fwww.amazon.jobs%2Fcontent%2Fen%2Fteams%2Famazon-web-services%2F | success | crawl_list |  | 28.5s |
| 18 | MP Materials | https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=2025028d-7acd-4c20-b3da-c49a0d760dac | success | crawl_ats |  | 7.75s |
| 19 | Slotmill | https://slotmill.com/careers | success | crawl_list |  | 20.45s |
| 20 | Grafana Labs | https://job-boards.greenhouse.io/grafanalabs | success | crawl_ats | 105 | 22.01s |
