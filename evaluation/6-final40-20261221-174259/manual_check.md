# Manual check of the 40-URL run

Every "success" was opened by hand.

- **Correct (24):** Epidemic Sound, BluMetric, Auto & General, Smadex, RMS, Diconium, Curam Care Homes, Nordea, TOMRA,
  ABN AMRO, IBM, ZF, Saab, ELIS, If, Joule Resources, EXL, Spruce, viadee, Supercell, Endeavour Group, Mühlbauer,
  Launchmetrics, SRK Consulting.
- **Questionable (2):** HARMAN (an Avature talent-community sign-up page, not the job search), Goodstart (a
  traineeships sub-list; the full search is careers.goodstart.org.au).
- **Wrong (4):** Eitech (a Teamtailor board with 0 jobs), Krankenhaus Düren (a SmartRecruiters "board" named `ni`
  with 0 jobs), Far East Organization (LinkedIn lists an SAP video as its website, so SAP's jobs were returned),
  Simplicity (a single job ad taken for the list).

So **24–26 of 40 correct (60–65%)** against 30/40 counted automatically. All four wrong cases came from bugs that were
fixed straight after this run (empty boards are rejected, a LinkedIn "website" that doesn't mention the company is no
longer crawled, one-job ad pages are not lists, short URL fragments are not boards); each now has a regression test.
