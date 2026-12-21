# Evaluation runs

Every run uses 20 random LinkedIn job postings (one per company), sampled with
`scripts/sample_linkedin_urls.py`. The URL lists are in `data/`. Each folder has the eval's `report.md`,
`results.csv` and `results.json` (with the agent's full step-by-step trace for every URL), plus the terminal output.

| Folder | URLs | Result | Notes |
|---|---|---|---|
| `1-tuning-20261221-162523` | `data/test_urls.txt` | 17/20 first run; 15/20 after fixes | The development set. The first run counted one wrong board as a success (a generic-name match), which led to requiring the LinkedIn job to be on any guessed board. The 15/20 re-run is in `2-heldout1-.../terminal.txt`. |
| `2-heldout1-20261221-164111` | `data/final_urls.txt` | 14/20 (70%) | First unseen set. |
| `3-heldout2-20261221-165653` | `data/final2_urls.txt` | 9/20 (45%) | Many enterprise portals; exposed generic gaps that were fixed afterwards. |
| `4-heldout3-20261221-170543` | `data/final3_urls.txt` | 16/20 (80%) | Manual check: 14 clearly right, 1 regional board without the job, 1 wrong (since fixed). |
| `5-heldout4-20261221-172837` | `data/final4_urls.txt` | 14/20 (70%); careers page reached 18/20 | After adding reading of the job data pages download, and iframe widgets. Manual check: 13 of 14 right (1 generic-name board match, since fixed). Exposed a crawl-budget bug (DHL) and LinkedIn "websites" that are news articles (CleanStart), both fixed. |

| `6-final40-20261221-174259` | `data/final_40_urls.txt` | 30/40 (75%) verified; careers page reached 34/40 (85%) | Larger sample. Manual check: 24–26/40 correct; see `manual_check.md`. The 4 wrong results were bugs, fixed afterwards. |
| `7-final40-fixed-20261221-181137` | `data/final_40_urls.txt` | 29/40 (72%) verified; careers page reached 33/40 (82%) | Same URLs after the fixes, final code. Manual check: 27–28/40 correct; see `manual_check.md`. |

New runs are written to `results/` (not committed); copy a run here to keep it.
