"""End-to-end tests of the agent on a fake internet that copies real site patterns."""
from __future__ import annotations

import asyncio

from jobsource.config import Settings
from jobsource.pipeline import JobSourceAgent
from tests.fakeweb import FakeWeb, li_company, li_job, site

GUEST = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{}"
COMPANY = "https://www.linkedin.com/company/{}/"


def cfg(**kw) -> Settings:
    c = Settings()
    c.linkedin_delay_s = 0
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def run(web, url, llm=None, **kw):
    return asyncio.run(JobSourceAgent(web, llm, cfg(**kw)).run(url))


def jobs_html(prefix: str, titles: list[str]) -> str:
    return "<ul>" + "".join(f'<li><a href="{prefix}/{t.lower().replace(" ", "-")}-{i}">{t}</a></li>'
                            for i, t in enumerate(titles)) + "</ul>"


TITLES = ["Senior Backend Engineer", "Product Designer", "Data Scientist", "Account Executive", "DevOps Engineer"]


# 1. The example from the brief: LinkedIn -> harvey.ai -> /careers -> Ashby board -----------------
def test_harvey_example_ashby():
    web = FakeWeb(
        {
            # no external apply link: LinkedIn stopped showing it to logged-out visitors in 2026
            GUEST.format(4427787182): li_job("Harvey", "harvey-ai", "Software Engineer, Agents"),
            COMPANY.format("harvey-ai"): li_company("https://www.harvey.ai"),
            "https://www.harvey.ai/": site("Harvey | Professional class AI", "<p>AI for law firms</p>",
                                           nav='<a href="/platform">Platform</a><a href="/customers">Customers</a>'
                                               '<a href="/careers">Careers</a><a href="/blog">Blog</a>'),
            "https://www.harvey.ai/careers": site("Careers at Harvey", "<p>Join us.</p>"
                                                  '<a href="https://jobs.ashbyhq.com/harvey?utm_source=58AzKxpoq0">'
                                                  "View open roles</a>"),
        },
        json={"https://api.ashbyhq.com/posting-api/job-board/harvey": {"jobs": [{}, {}, {}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4427787182/")
    assert r.status == "success", r.steps
    assert r.company_name == "Harvey"
    assert r.company_website == "https://www.harvey.ai/"
    assert r.website_source == "linkedin_company_page"
    assert r.job_list_url == "https://jobs.ashbyhq.com/harvey"
    assert r.careers_page == "https://www.harvey.ai/careers"
    assert r.method == "crawl_ats" and r.ats == "ashby" and r.job_count == 3


# 2. Greenhouse board embedded with a script tag on a footer "Join us" page -------------------------
def test_greenhouse_embed_in_footer_page():
    web = FakeWeb(
        {
            GUEST.format(4000000002): li_job("Northwind Labs", "northwind", "Data Engineer"),
            COMPANY.format("northwind"): li_company("https://northwind.io"),
            "https://northwind.io/": site("Northwind", "<p>Data tools</p>",
                                          footer='<a href="/about">About</a><a href="/join-us">Join us</a>'
                                                 '<a href="/privacy">Privacy</a>'),
            "https://northwind.io/join-us": site(
                "Work at Northwind", '<div id="grnhse_app"></div>',
                head='<script src="https://boards.greenhouse.io/embed/job_board/js?for=northwindlabs"></script>'),
        },
        json={"https://boards-api.greenhouse.io/v1/boards/northwindlabs/jobs": {"jobs": [{}] * 7}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/data-engineer-at-northwind-labs-4000000002?refId=x")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://job-boards.greenhouse.io/northwindlabs"
    assert r.ats == "greenhouse" and r.job_count == 7


# 3. Self-hosted list, Finnish site: "Ura" -> "Avoimet työpaikat" -> list of job ads ----------------
def test_self_hosted_finnish_list():
    web = FakeWeb(
        {
            GUEST.format(4000000003): li_job("Blue Fjord Oy", "blue-fjord", "Ohjelmistokehittäjä"),
            COMPANY.format("blue-fjord"): li_company("https://www.bluefjord.fi"),
            "https://www.bluefjord.fi/": site("Blue Fjord", "<p>Tervetuloa</p>",
                                              nav='<a href="/palvelut">Palvelut</a><a href="/ura">Ura</a>'
                                                  '<a href="/yhteystiedot">Yhteystiedot</a>'),
            "https://www.bluefjord.fi/ura": site("Ura Blue Fjordilla", "<p>Tule meille töihin!</p>"
                                                 '<a href="/ura/avoimet-tyopaikat">Avoimet työpaikat</a>'),
            "https://www.bluefjord.fi/ura/avoimet-tyopaikat": site(
                "Avoimet työpaikat", jobs_html("/ura/avoimet-tyopaikat", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000003/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://www.bluefjord.fi/ura/avoimet-tyopaikat"
    assert r.method == "crawl_list" and r.ats == ""


# 4. careers.<domain> subdomain that links to individual Workday jobs ------------------------------
def test_workday_via_careers_subdomain():
    web = FakeWeb(
        {
            GUEST.format(4000000004): li_job("Contoso", "contoso", "Cloud Engineer"),
            COMPANY.format("contoso"): li_company("https://www.contoso.com"),
            "https://www.contoso.com/": site("Contoso", "<p>Enterprise</p>",
                                             footer='<a href="https://careers.contoso.com/">Careers</a>'
                                                    '<a href="https://twitter.com/contoso">Twitter</a>'),
            "https://careers.contoso.com/": site(
                "Careers | Contoso", "<p>Build the future with us.</p>"
                '<a href="https://contoso.wd5.myworkdayjobs.com/en-US/External/job/Seattle/Cloud-Engineer_R123">'
                "Cloud Engineer</a>"
                '<a href="https://contoso.wd5.myworkdayjobs.com/en-US/External">Search all jobs</a>'),
            "https://contoso.wd5.myworkdayjobs.com/External": site("Contoso Careers", "<p>Workday</p>"),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000004/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://contoso.wd5.myworkdayjobs.com/External"
    assert r.ats == "workday"


# 5. Nothing links to careers, but /careers exists (guessed path) and uses Lever ---------------------
def test_guessed_careers_path_lever():
    web = FakeWeb(
        {
            GUEST.format(4000000005): li_job("Acme Robotics", "acme-robotics", "Robotics Engineer"),
            COMPANY.format("acme-robotics"): li_company("https://acmerobotics.com"),
            "https://acmerobotics.com/": site("Acme Robotics", "<p>Robots</p>",
                                              nav='<a href="/product">Product</a><a href="/contact">Contact</a>'),
            "https://acmerobotics.com/careers": site(
                "Careers - Acme Robotics", '<a href="https://jobs.lever.co/acme-robotics/123-abc">Robotics Engineer</a>'),
        },
        json={"https://api.lever.co/v0/postings/acme-robotics?mode=json": [{}, {}]},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000005/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://jobs.lever.co/acme-robotics"
    assert r.method == "guess_ats" and r.job_count == 2


# 6. LinkedIn company page blocked -> website from the apply link's domain ---------------------------
def test_website_from_apply_link_when_company_page_blocked():
    web = FakeWeb(
        {
            GUEST.format(4000000006): li_job("Initech", "initech", "QA Analyst",
                                             "https://careers.initech.com/job/qa-analyst-991"),
            COMPANY.format("initech"): (999, "<html>Request denied</html>"),
            "https://initech.com/": site("Initech", "<p>Software</p>",
                                         nav='<a href="https://careers.initech.com/">Careers</a>'),
            "https://careers.initech.com/": site("Initech careers", '<a href="/jobs">See all open positions</a>'),
            "https://careers.initech.com/jobs": site("Open positions", jobs_html("/job", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000006/")
    assert r.status == "success", r.steps
    assert r.website_source == "apply_link_domain"
    assert r.company_website == "https://initech.com/"
    assert r.job_list_url == "https://careers.initech.com/jobs"


# 7. Company site down -> the ATS behind LinkedIn's apply button is used ---------------------------
def test_apply_link_ats_fallback_when_site_down():
    web = FakeWeb(
        {
            GUEST.format(4000000007): li_job("Hooli", "hooli", "SRE",
                                             "https://job-boards.greenhouse.io/hooli/jobs/555?gh_src=li"),
            COMPANY.format("hooli"): li_company("https://hooli.xyz"),
            "https://hooli.xyz/": (0, ""),
            "https://www.hooli.xyz/": (0, ""),
        },
        json={"https://boards-api.greenhouse.io/v1/boards/hooli/jobs": {"jobs": [{}] * 12}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000007/", use_ats_probe=False)
    assert r.status == "success", r.steps
    assert r.method == "linkedin_apply_link_ats"
    assert r.job_list_url == "https://job-boards.greenhouse.io/hooli" and r.job_count == 12


# 8. LinkedIn serves an auth wall -> clean failure at the LinkedIn stage -----------------------------
def test_linkedin_blocked():
    web = FakeWeb({GUEST.format(4000000008): (999, ""),
                   "https://www.linkedin.com/jobs/view/4000000008/": (999, "")})
    r = run(web, "https://www.linkedin.com/jobs/view/4000000008/")
    assert r.status == "failed" and r.failed_stage == "linkedin"


def test_not_a_linkedin_url():
    r = run(FakeWeb({}), "https://example.com/hello")
    assert r.status == "failed" and r.failed_stage == "linkedin"


# 9. A careers page with no visible job list and no LLM -> "partial" -------------------------------
CULTURE_SITE = {
    GUEST.format(4000000009): li_job("Stark Foods", "stark-foods", "Food Scientist"),
    COMPANY.format("stark-foods"): li_company("https://starkfoods.com"),
    "https://starkfoods.com/": site("Stark Foods", "<p>Food</p>", nav='<a href="/careers">Careers</a>'),
    "https://starkfoods.com/careers": site(
        "Careers at Stark Foods", "<p>Our culture and values. We care about people.</p>"
        '<a href="/company/teams-hub">Explore teams</a><a href="/about">About us</a>'),
    "https://starkfoods.com/company/teams-hub": site(
        "Teams", "<p>Find where you fit.</p>" + jobs_html("/positions", TITLES)),
}


def test_careers_only_is_partial_without_llm():
    r = run(FakeWeb(dict(CULTURE_SITE)), "https://www.linkedin.com/jobs/view/4000000009/", use_ats_probe=False)
    assert r.status == "partial", r.steps
    assert r.job_list_url == "https://starkfoods.com/careers"


# 10. Same site, with the LLM agent: it clicks "Explore teams" and reaches the list ----------------
class FakeLLM:
    def __init__(self):
        self.prompts = []

    async def json(self, system, user):
        self.prompts.append(user)
        if "teams-hub" in user.split("Current URL:")[1].split("\n")[0]:
            return {"action": "done", "reason": "lists positions"}
        for line in user.splitlines():
            if "Explore teams" in line and line.startswith("["):
                return {"action": "click", "index": int(line[1:line.index("]")]), "reason": "teams has roles"}
        return {"action": "give_up"}


def test_llm_agent_reaches_hidden_list():
    llm = FakeLLM()
    r = run(FakeWeb(dict(CULTURE_SITE)), "https://www.linkedin.com/jobs/view/4000000009/", llm=llm, use_ats_probe=False)
    assert r.status == "success", r.steps
    assert r.method == "llm_agent"
    assert r.job_list_url == "https://starkfoods.com/company/teams-hub"
    assert r.verified  # our own job-list check confirmed what the LLM chose
    assert len(llm.prompts) >= 1


# 11. No careers anywhere on the site -> ATS slug probe finds a Greenhouse board -------------------
def test_ats_slug_probe():
    web = FakeWeb(
        {
            GUEST.format(4000000011): li_job("Globex", "globex", "Sales Manager"),
            COMPANY.format("globex"): li_company("https://globex.example"),
            "https://globex.example/": site("Globex", "<p>We sell things</p>", nav='<a href="/shop">Shop</a>'),
        },
        json={"https://boards-api.greenhouse.io/v1/boards/globex/jobs": {"jobs": [
            {"title": "Sales Manager"}, {"title": "Accountant"}, {"title": "Buyer"}, {"title": "Driver"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000011/")
    assert r.status == "success", r.steps
    assert r.method == "ats_slug_probe" and r.job_list_url == "https://job-boards.greenhouse.io/globex"


# 11b. Real case (Enterprise Solutions from Michael Page): a board under a generic name ('enterprise') that
#      doesn't list the LinkedIn job belongs to someone else, so it must NOT be accepted
def test_ats_slug_probe_rejects_board_without_the_job():
    web = FakeWeb(
        {
            GUEST.format(4461968146): li_job("Enterprise Solutions from Michael Page", "mp-es", "Senior Lead Recruiter"),
            COMPANY.format("mp-es"): li_company("https://www.enterprise.michaelpage.com"),
            "https://www.enterprise.michaelpage.com/": site("Enterprise Solutions", "<p>RPO</p>",
                nav='<a href="/advice/insights/what-is-skills-first-hiring">What is skills-first hiring?</a>'),
        },
        json={"https://enterprise.recruitee.com/api/offers": {"offers": [{"title": "Barista"}, {"title": "Chef"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4461968146/")
    assert r.status == "failed" and r.job_list_url == ""
    assert not any("/advice/insights/" in u for u in web.requested)  # articles about hiring aren't careers pages


# 12. No company link on LinkedIn at all -> web search finds the website ---------------------------
def test_web_search_fallback_for_website():
    ddg = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FUmbrella">W</a>'
           '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.umbrella-corp.com%2Fabout">Umbrella</a>')
    web = FakeWeb(
        {
            GUEST.format(4000000012): li_job("Umbrella Corporation", None, "Lab Technician"),
            "https://www.linkedin.com/jobs/view/4000000012/": li_job("Umbrella Corporation", None, "Lab Technician"),
            "https://html.duckduckgo.com/html/?q=Umbrella+Corporation+official+website": site("DDG", ddg),
            "https://umbrella-corp.com/": site("Umbrella Corporation", "<p>Pharma</p>",
                                               nav='<a href="/careers">Careers</a>'),
            "https://umbrella-corp.com/careers": site("Careers", jobs_html("/careers/job", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000012/")
    assert r.status == "success", r.steps
    assert r.website_source == "web_search"
    assert r.job_list_url == "https://umbrella-corp.com/careers"


# 13. The careers link sits on the homepage as a direct ATS link ----------------------------------
def test_ats_link_directly_on_homepage():
    web = FakeWeb(
        {
            GUEST.format(4000000013): li_job("Pied Piper", "pied-piper", "Compression Engineer"),
            COMPANY.format("pied-piper"): li_company("https://piedpiper.com"),
            "https://piedpiper.com/": site("Pied Piper", "<p>Middle out</p>",
                                           footer='<a href="https://apply.workable.com/pied-piper/">We\'re hiring</a>'),
        },
        json={"https://apply.workable.com/api/v1/widget/accounts/pied-piper": {"jobs": [{}] * 5}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000013/")
    assert r.status == "success", r.steps
    assert r.method == "homepage_ats" and r.job_list_url == "https://apply.workable.com/pied-piper/"


# 14. Decoys: blog post about careers and a LinkedIn "jobs" link must not be chosen ---------------
def test_ignores_decoy_links():
    web = FakeWeb(
        {
            GUEST.format(4000000014): li_job("Vandelay", "vandelay", "Importer"),
            COMPANY.format("vandelay"): li_company("https://vandelay.com"),
            "https://vandelay.com/": site(
                "Vandelay Industries", "<p>Import/export</p>"
                '<a href="/blog/career-advice-for-importers">Career advice for importers</a>'
                '<a href="https://www.linkedin.com/company/vandelay/jobs">Jobs on LinkedIn</a>',
                footer='<a href="/company/careers">Careers</a>'),
            "https://vandelay.com/company/careers": site(
                "Careers", '<iframe src="https://vandelay.recruitee.com/embed"></iframe>'),
        },
        json={"https://vandelay.recruitee.com/api/offers": {"offers": [{}] * 3}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000014/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://vandelay.recruitee.com/"
    assert not any("career-advice" in u for u in web.requested)


# 15. DuckDuckGo blocks the search -> Bing finds the website ---------------------------------------
def test_bing_search_when_duckduckgo_blocks():
    import base64

    enc = "a1" + base64.urlsafe_b64encode(b"https://www.eatsoylent.com/about").decode().rstrip("=")
    bing = (f'<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?!&&p=x&u={enc}&ntb=1">Soylent</a></h2></li>'
            '<a href="https://www.bing.com/images">Images</a>')
    web = FakeWeb(
        {
            GUEST.format(4000000015): li_job("Soylent Foods", None, "Food Technologist"),
            "https://www.linkedin.com/jobs/view/4000000015/": li_job("Soylent Foods", None, "Food Technologist"),
            "https://html.duckduckgo.com/html/?q=Soylent+Foods+official+website": (202, "<html>anomaly</html>"),
            "https://lite.duckduckgo.com/lite/?q=Soylent+Foods+official+website": (403, "<html>blocked</html>"),
            "https://www.bing.com/search?q=Soylent+Foods+official+website&setlang=en&cc=US": site("Bing", bing),
            "https://eatsoylent.com/": site("Soylent Foods", "<p>Food</p>", nav='<a href="/jobs">Jobs</a>'),
            "https://eatsoylent.com/jobs": site("Jobs at Soylent Foods", jobs_html("/jobs", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000015/")
    assert r.status == "success", r.steps
    assert r.website_source == "web_search" and r.job_list_url == "https://eatsoylent.com/jobs"


# 16. LinkedIn redirects the guest to a sign-up page -> treated as blocked --------------------------
def test_linkedin_redirect_to_signup_is_blocked():
    web = FakeWeb(
        {"https://www.linkedin.com/signup/cold-join": site("Sign Up | LinkedIn", "<p>Join now</p>")},
        redirects={GUEST.format(4000000016): "https://www.linkedin.com/signup/cold-join",
                   "https://www.linkedin.com/jobs/view/4000000016/": "https://www.linkedin.com/signup/cold-join"},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000016/")
    assert r.status == "failed" and r.failed_stage == "linkedin"


# 17. What happened on a real run: LinkedIn company page answers 999, search finds nothing ->
#     the company's domain is guessed from its name + LinkedIn country (uk -> .co.uk) and checked
def test_domain_guess_when_company_page_999_and_search_fails():
    web = FakeWeb(
        {
            GUEST.format(4503677114): li_job("AF Selection", "af-selection", "Graphic Designer").replace(
                "https://www.linkedin.com/company/af-selection", "https://uk.linkedin.com/company/af-selection"),
            COMPANY.format("af-selection"): (999, ""),
            "https://uk.linkedin.com/company/af-selection/": (999, ""),
            "https://afselection.com/": site("Domain for sale", "<p>This domain is for sale! Buy this domain.</p>"),
            "https://afselection.co.uk/": site("AF Selection | Recruitment specialists", "<p>AF Selection</p>",
                                               nav='<a href="/jobs">Jobs</a>'),
            "https://afselection.co.uk/jobs": site("Current vacancies", jobs_html("/jobs", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4503677114/")
    assert r.status == "success", r.steps
    assert r.website_source == "domain_guess" and r.company_website == "https://afselection.co.uk/"
    assert r.job_list_url == "https://afselection.co.uk/jobs"


def test_removed_job_gets_a_clear_message():
    web = FakeWeb({GUEST.format(4427787182): (404, "x"), "https://www.linkedin.com/jobs/view/4427787182/": (404, "x")})
    r = run(web, "https://www.linkedin.com/jobs/view/4427787182/")
    assert r.status == "failed" and "doesn't exist any more" in r.note


# 18. Real case (YourProject GmbH): German "Jobs & Karriere" page whose job cards are empty links
#     to /karriere/<role>/ pages. The list must be recognised on /karriere/ itself.
def test_karriere_page_with_card_links():
    cards = "".join(f'<div class="card"><a href="/karriere/{slug}/"></a></div>'
                    for slug in ("angular-entwickler-m-w-d", "full-stack-developer-m-w-d",
                                 "senior-frontend-entwickler-m-w-d", "werkstudent-m-w-d-im-bereich-webentwicklung"))
    web = FakeWeb(
        {
            GUEST.format(4443333264): li_job("YourProject GmbH", "yourproject-gmbh", "Angular-Entwickler (m/w/d)"),
            COMPANY.format("yourproject-gmbh"): li_company("http://www.yourproject.io"),
            "https://www.yourproject.io/": site("YourProject: Gemeinsame Bearbeitung von Bauprojekten", "<p>Bau</p>",
                                                nav='<a href="/produkt/">Produkt</a><a href="/karriere/">Jobs &amp; Karriere</a>'),
            "https://www.yourproject.io/karriere/": site("Jobs & Karriere - YourProject", "<p>Werde Teil des Teams</p>" + cards),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4443333264/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://www.yourproject.io/karriere/" and r.method == "crawl_list"
    assert "LinkedIn job is listed here" in r.note
    assert not any("angular-entwickler" in u for u in web.requested)  # didn't open the job ads one by one


# 19. Real case (AF Selection, a recruitment agency): LinkedIn lists ".../contact" as the website, and the site
#     has a "Job Descriptions" page of templates for clients. The vacancies page must win.
def test_agency_contact_website_and_job_description_templates():
    templates = "".join(f'<a href="/clients/job-descriptions/{t}/">{t.replace("-", " ").title()}</a>'
                        for t in ("graphic-designer", "account-manager", "office-manager", "sales-executive", "it-engineer"))
    web = FakeWeb(
        {
            GUEST.format(4503677114): li_job("AF Selection", "af-selection", "Graphic Desiger"),
            COMPANY.format("af-selection"): li_company("http://www.afselection.co.uk/contact"),
            "https://www.afselection.co.uk/": site(
                "Recruitment Agency - AF Selection", "<p>Recruitment</p>",
                nav='<a href="/candidates/latest-jobs/">Latest jobs</a><a href="/clients/job-descriptions/">Job Descriptions</a>'
                    '<a href="/join-our-team/">Join our team</a><a href="/contact/">Contact</a>'),
            "https://www.afselection.co.uk/clients/job-descriptions/": site("Job Descriptions", templates),
            "https://www.afselection.co.uk/join-our-team/": site("Join our team", "<p>Work with us at AF Selection.</p>"),
            "https://www.afselection.co.uk/candidates/latest-jobs/": site(
                "Latest jobs", jobs_html("/jobs", ["Graphic Designer", "Payroll Administrator", "Sales Executive",
                                                   "Account Manager"])),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4503677114/")
    assert r.status == "success", r.steps
    assert r.company_website == "https://www.afselection.co.uk/"
    assert r.job_list_url == "https://www.afselection.co.uk/candidates/latest-jobs/"


# 20. Two job lists on one site: the one that contains the LinkedIn job wins
def test_prefers_the_list_with_the_linkedin_job():
    web = FakeWeb(
        {
            GUEST.format(4000000020): li_job("Wayne Enterprises", "wayne", "Applied Scientist"),
            COMPANY.format("wayne"): li_company("https://wayne.com"),
            "https://wayne.com/": site("Wayne Enterprises", "<p>x</p>",
                                       nav='<a href="/careers/internships">Internships</a><a href="/careers/open-positions">Open positions</a>'),
            "https://wayne.com/careers/internships": site("Internships", jobs_html("/careers/internships", [
                "Marketing Intern", "Finance Intern", "Engineering Intern", "Design Intern"])),
            "https://wayne.com/careers/open-positions": site("Open positions", jobs_html("/careers/open-positions", [
                "Applied Scientist", "Security Engineer", "Product Manager", "Data Analyst"])),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000020/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://wayne.com/careers/open-positions"


# 21. Real case (Harvey, Dec 2026): the careers page says "Join our team" and quotes job titles, but the job
#     list is loaded by a widget we can't see. It must not be called a list; the Ashby board that lists the
#     LinkedIn job is found by the name probe instead.
def test_careers_page_without_list_is_not_a_list_and_probe_finds_board():
    web = FakeWeb(
        {
            GUEST.format(4485164474): li_job("Harvey", "harvey-ai", "Deal Operations Analyst"),
            COMPANY.format("harvey-ai"): li_company("http://www.harvey.ai"),
            "https://www.harvey.ai/": site("Harvey | AI for legal", "<p>x</p>", nav='<a href="/careers">Careers</a>'),
            "https://www.harvey.ai/careers": site(
                "Careers | Harvey", "<h2>Join our team</h2><p>We're hiring. Open roles across teams.</p>"
                "<p>Jane, Senior Software Engineer. Max, Product Designer. Ana, Data Scientist. Li, Legal Engineer.</p>"
                '<a href="/about">About</a><a href="/blog">Blog</a>'),
        },
        json={"https://api.ashbyhq.com/posting-api/job-board/harvey": {"jobs": [
            {"title": "Deal Operations Analyst"}, {"title": "Software Engineer, Agents"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4485164474/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://jobs.ashbyhq.com/harvey" and r.method == "ats_slug_probe"
    assert r.careers_page == "https://www.harvey.ai/careers"


# 22. Output URLs lose #fragments (tracking / single-page-app state)
def test_fragments_are_stripped():
    web = FakeWeb(
        {
            GUEST.format(4000000022): li_job("Stellar", "stellar", "Marketing Manager"),
            COMPANY.format("stellar"): li_company("https://stellar.example"),
            "https://stellar.example/": site("Stellar", "<p>x</p>", nav='<a href="/job-results#/">Browse Jobs</a>'),
            "https://stellar.example/job-results": site("Job Search", jobs_html("/jobs", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000022/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://stellar.example/job-results"


# 23. Real case (Slotmill): a small studio's careers page with a single job, the LinkedIn one
def test_single_job_careers_page():
    web = FakeWeb(
        {
            GUEST.format(4401921304): li_job("Slotmill", "slotmill", "DevOps Engineer"),
            COMPANY.format("slotmill"): li_company("http://www.slotmill.com"),
            "https://www.slotmill.com/": site("Slotmill", "<p>Games</p>", nav='<a href="/careers">careers</a>'),
            "https://www.slotmill.com/careers": site("Careers | Join Our Game Studio",
                                                     '<p>We are a small team.</p><a href="/careers/devops-engineer">DevOps Engineer</a>'),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4401921304/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://www.slotmill.com/careers"


# 24. Real case (Bass Pro Shops): the homepage answers 403 to bots, but careers.<domain> is open
def test_blocked_homepage_falls_back_to_careers_subdomain():
    web = FakeWeb(
        {
            GUEST.format(4493928169): li_job("Bass Pro Shops", "bassproshops", "Distribution Operations Manager"),
            COMPANY.format("bassproshops"): li_company("http://www.basspro.com"),
            "https://www.basspro.com/": (403, "<html><title>Access Denied</title></html>"),
            "https://basspro.com/": (403, "<html><title>Access Denied</title></html>"),
            "http://www.basspro.com/": (403, "<html><title>Access Denied</title></html>"),
            "https://careers.basspro.com/": site("Careers at Bass Pro Shops",
                                                 '<a href="https://basspro.wd1.myworkdayjobs.com/en-US/BPS_External">Search jobs</a>'),
            "https://basspro.wd1.myworkdayjobs.com/BPS_External": site("Bass Pro careers", "<p>Workday</p>"),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4493928169/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://basspro.wd1.myworkdayjobs.com/BPS_External"


# 25. Real case (an NHS trust): "Working for us" -> a page that links to the trust's NHS Jobs listings
def test_working_for_us_and_nhs_jobs():
    web = FakeWeb(
        {
            GUEST.format(4504595750): li_job("Nottinghamshire Healthcare NHS Foundation Trust",
                                             "nottinghamshire-healthcare", "Community Mental Health Nurse"),
            COMPANY.format("nottinghamshire-healthcare"): li_company("http://www.nottinghamshirehealthcare.nhs.uk/"),
            "https://www.nottinghamshirehealthcare.nhs.uk/": site(
                "Nottinghamshire Healthcare NHS Foundation Trust", "<p>Care</p>",
                nav='<a href="/our-services">Our services</a><a href="/working-for-us">Working for us</a>'),
            "https://www.nottinghamshirehealthcare.nhs.uk/working-for-us": site(
                "Working for us", '<a href="https://www.jobs.nhs.uk/candidate/search/results?employerName=Nottinghamshire'
                '%20Healthcare%20NHS%20Foundation%20Trust">View our current vacancies on NHS Jobs</a>'),
            "https://www.jobs.nhs.uk/candidate/search/results?employerName=Nottinghamshire%20Healthcare%20NHS%20Foundation%20Trust":
                site("Search results | NHS Jobs", "<p>120 jobs found</p>"),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4504595750/")
    assert r.status == "success", r.steps
    assert r.ats == "nhs_jobs" and r.job_list_url.startswith("https://www.jobs.nhs.uk/candidate/search/results")


# 26. Real case (Expert360): the careers page shows one job (not the LinkedIn one) with a link to its ad
def test_careers_page_with_one_other_job_is_still_the_list():
    web = FakeWeb(
        {
            GUEST.format(4495645386): li_job("Expert360", "expert-360", "Sales Development Representative - Accounting SaaS"),
            COMPANY.format("expert-360"): li_company("https://expert360.com"),
            "https://expert360.com/": site("Expert360", "<p>Talent</p>", nav='<a href="/company/careers">Careers</a>'),
            "https://expert360.com/company/careers": site(
                "Careers | Expert360", '<a href="/careers/hr-practice-sales-director">HR Practice Sales Director Expert360 HQ</a>'),
            "https://expert360.com/careers/hr-practice-sales-director": site(
                "HR Practice Sales Director | Expert360 Careers", '<script type="application/ld+json">{"@type":"JobPosting"}</script>'),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4495645386/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://expert360.com/company/careers"


# 27. The brief's example on today's Harvey site: harvey.ai/careers lists the jobs itself (fed by Ashby).
#     The agent reports that page AND the Ashby board behind it, which is the brief's expected answer.
def test_self_hosted_list_also_reports_ats_board():
    from jobsource.eval import matches
    web = FakeWeb(
        {
            GUEST.format(4485164474): li_job("Harvey", "harvey-ai", "Deal Operations Analyst"),
            COMPANY.format("harvey-ai"): li_company("http://www.harvey.ai"),
            "https://www.harvey.ai/": site("Harvey", "<p>x</p>", nav='<a href="/careers">Careers</a>'),
            "https://www.harvey.ai/careers": site("Careers | Harvey", jobs_html("/careers", [
                "Deal Operations Analyst", "Software Engineer, Agents", "Legal Engineer", "Account Executive"])),
        },
        json={"https://api.ashbyhq.com/posting-api/job-board/harvey": {"jobs": [
            {"title": "Deal Operations Analyst"}, {"title": "Software Engineer, Agents"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4485164474/")
    assert r.status == "success" and r.job_list_url == "https://www.harvey.ai/careers"
    assert r.ats_board == "https://jobs.ashbyhq.com/harvey"
    assert matches(r, "https://jobs.ashbyhq.com/harvey?utm_source=58AzKxpoq0")


# 28. Real case (F-Secure): the careers page lists jobs whose ads live on Jobylon, a job board we don't know
def test_careers_page_linking_to_unknown_job_board():
    ads = "".join(f'<div><h3>{t}</h3><a href="https://emp.jobylon.com/jobs/{i}-f-secure-{t.lower().replace(" ", "-")}/">View job</a></div>'
                  for i, t in enumerate(["MLOps Engineer", "Rewards Advisor", "Machine Learning Engineer"], 338053))
    web = FakeWeb(
        {
            GUEST.format(4499241086): li_job("F-Secure Corporation", "f-secure-corporation", "Designer, 2 people"),
            COMPANY.format("f-secure-corporation"): li_company("https://www.f-secure.com"),
            "https://www.f-secure.com/": site("F-Secure", "<p>x</p>", nav='<a href="https://company.f-secure.com/en/careers">Liity joukkoomme</a>'),
            "https://company.f-secure.com/en/careers": site("Careers | F-Secure", ads),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4499241086/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://company.f-secure.com/en/careers"


# 29. Real case (Shopee): job ads at /job-detail/<id>
def test_job_detail_links():
    rows = "".join(f'<a href="/job-detail/{i}">{t}</a>' for i, t in enumerate(
        ["Software Engineer - ShopeePay", "Data Analyst", "Product Manager", "Backend Engineer"], 100))
    web = FakeWeb(
        {
            GUEST.format(4494761764): li_job("Shopee", "shopee", "Software Engineer - ShopeePay"),
            COMPANY.format("shopee"): li_company("http://careers.shopee.com/"),
            "https://careers.shopee.com/": site("Shopee Careers", "<p>x</p>", nav='<a href="/jobs">Jobs</a>'),
            "https://careers.shopee.com/jobs": site("Shopee Careers - Jobs", rows),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4494761764/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://careers.shopee.com/jobs" and "LinkedIn job is listed here" in r.note


# 30. Real case (Aramex): aramex.io is a parked domain; aramex.com behind a bot wall is the real site
def test_parked_domain_rejected_and_bot_walled_exact_domain_accepted():
    web = FakeWeb(
        {
            GUEST.format(4498166735): li_job("Aramex", "aramex", "Lawyer").replace(
                "https://www.linkedin.com/company/aramex", "https://ae.linkedin.com/company/aramex"),
            COMPANY.format("aramex"): (999, ""),
            "https://ae.linkedin.com/company/aramex/": li_company(None),
            "https://aramex.io/": site("Domain Registered at Safenames", "<p>This domain aramex.io has been registered "
                                       "by Safenames on behalf of its client. Aramex.</p>" + "x " * 200),
            "https://aramex.com/": (403, "<html><title>Access denied</title></html>"),
            "https://careers.aramex.com/": site("Careers at Aramex", '<a href="https://aramex.wd3.myworkdayjobs.com/en-US/Aramex">Jobs</a>'),
            "https://aramex.wd3.myworkdayjobs.com/Aramex": site("Aramex jobs", "<p>Workday</p>"),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4498166735/")
    assert r.company_website == "https://aramex.com/", r.steps
    assert r.status == "success" and r.ats == "workday"


# 31. Real case (DfT Operator): LinkedIn lists a gov.uk organisation page; crawl from that page, not gov.uk
def test_shared_host_deep_link_is_kept():
    web = FakeWeb(
        {
            GUEST.format(4503365795): li_job("DfT Operator", "dft-operator-limited", "Senior Legal Counsel"),
            COMPANY.format("dft-operator-limited"): li_company("https://www.gov.uk/government/organisations/dft-operator-limited"),
            "https://www.gov.uk/government/organisations/dft-operator-limited": site(
                "DfT Operator - GOV.UK", "<p>x</p>", nav='<a href="https://dftoperator.teamtailor.com/jobs">Jobs at DfT Operator</a>'),
            "https://dftoperator.teamtailor.com/jobs": site("DfT Operator jobs", "<p>teamtailor</p>"
                                                            '<a href="/jobs/123-senior-legal-counsel">Senior Legal Counsel</a>'),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4503365795/")
    assert r.company_website == "https://www.gov.uk/government/organisations/dft-operator-limited", r.steps
    assert r.status == "success" and r.job_list_url == "https://dftoperator.teamtailor.com/jobs"


# 32. Real case (Xebia): the careers page links several regional boards; pick the one with the LinkedIn job
def test_prefers_regional_board_that_lists_the_job():
    web = FakeWeb(
        {
            GUEST.format(4503096172): li_job("Xebia", "xebia", "Senior Backend Engineer (AI-Driven)"),
            COMPANY.format("xebia"): li_company("https://xebia.com"),
            "https://xebia.com/": site("Xebia", "<p>x</p>", nav='<a href="/careers/">Careers</a>'),
            "https://xebia.com/careers/": site("Join Xebia",
                '<a href="https://job-boards.greenhouse.io/xebiaapac">APAC jobs</a>'
                '<a href="https://job-boards.greenhouse.io/xebiaeurope">Europe jobs</a>'),
        },
        json={"https://boards-api.greenhouse.io/v1/boards/xebiaapac/jobs": {"jobs": [{"title": "Sales Lead"}]},
              "https://boards-api.greenhouse.io/v1/boards/xebiaeurope/jobs": {"jobs": [
                  {"title": "Senior Backend Engineer (AI-Driven)"}, {"title": "Data Engineer"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4503096172/")
    assert r.status == "success" and r.job_list_url == "https://job-boards.greenhouse.io/xebiaeurope", r.steps


# 33. Real case (SSENSE): the careers home shows a few featured jobs; /jobs has the full list -> take /jobs
def test_fuller_list_replaces_featured_jobs():
    featured = jobs_html("/jobs", ["Lead Corporate Accountant", "Senior Accounting Analyst", "Store Manager",
                                   "Visual Merchandiser"])
    full = jobs_html("/jobs", [f"Role {i} Engineer" for i in range(30)])
    web = FakeWeb(
        {
            GUEST.format(4470763174): li_job("SSENSE", "ssense_2", "Spécialiste principal.e DevOps // Senior DevOps Specialist"),
            COMPANY.format("ssense_2"): li_company("https://www.ssense.com"),
            "https://www.ssense.com/": site("SSENSE", "<p>x</p>", nav='<a href="https://careers.ssense.com/">careers</a>'),
            "https://careers.ssense.com/": site("Welcome to our careers page", featured,
                                                nav='<a href="/jobs">Jobs</a>'),
            "https://careers.ssense.com/jobs": site("Current job openings", full),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4470763174/")
    assert r.status == "success" and r.job_list_url == "https://careers.ssense.com/jobs", r.steps


# 34. Real case (Love2shop): LinkedIn lists a business.<domain> site that blocks bots; the main site is open
def test_blocked_subdomain_falls_back_to_main_domain():
    web = FakeWeb(
        {
            GUEST.format(4495599615): li_job("Love2shop", "love2shopofficial", "Senior DevOps Engineer"),
            COMPANY.format("love2shopofficial"): li_company("https://business.love2shop.co.uk/"),
            "https://business.love2shop.co.uk/": (403, "<html><title>Forbidden</title></html>"),
            "http://business.love2shop.co.uk/": (403, "<html><title>Forbidden</title></html>"),
            "https://www.love2shop.co.uk/": site("Love2shop", "<p>Gift cards</p>", footer='<a href="/careers">Careers</a>'),
            "https://www.love2shop.co.uk/careers": site("Careers at Love2shop",
                                                        jobs_html("/careers/job", ["Senior DevOps Engineer", "Analyst",
                                                                                    "Customer Service Advisor"])),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4495599615/")
    assert r.status == "success" and r.job_list_url == "https://www.love2shop.co.uk/careers", r.steps


# 35. Jobs in an embedded widget (<iframe>), found without a browser: the widget page is fetched directly
def test_jobs_in_iframe_widget_without_browser():
    web = FakeWeb(
        {
            GUEST.format(4000000035): li_job("Fjord Freight", "fjord-freight", "Truck Driver"),
            COMPANY.format("fjord-freight"): li_company("https://fjordfreight.example"),
            "https://fjordfreight.example/": site("Fjord Freight", "<p>x</p>", nav='<a href="/careers/">Careers</a>'),
            "https://fjordfreight.example/careers/": site("Careers - Fjord Freight",
                                                          '<iframe src="https://widgets.fjordfreight.example/jobs.html"></iframe>'),
            "https://widgets.fjordfreight.example/jobs.html": "<html><body>" + jobs_html(
                "/vacancy", ["Warehouse Manager", "Logistics Coordinator", "Truck Driver", "Software Developer"]) + "</body></html>",
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4000000035/")
    assert r.status == "success", r.steps
    assert r.job_list_url == "https://fjordfreight.example/careers/" and "LinkedIn job is listed here" in r.note


# 36. Real case (Silver Hills, Dec 2026): a board under the first word only ("silver") with a one-word title
#     ("Designer") is not evidence. The probe must not accept it.
def test_probe_rejects_generic_slug_and_one_word_title():
    web = FakeWeb(
        {
            GUEST.format(4501267951): li_job("Silver Hills", "silver-hills-bakery", "Designer"),
            COMPANY.format("silver-hills-bakery"): li_company("https://silverhills.com"),
            "https://silverhills.com/": site("Silver Hills", "<p>Bread</p>", nav='<a href="/shop">Shop</a>'),
        },
        json={"https://api.ashbyhq.com/posting-api/job-board/silver": {"jobs": [{"title": "Designer"}, {"title": "PM"}]}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4501267951/")
    assert r.status != "success" or "silver" not in r.job_list_url.split("/")[-1], r.steps


# 37. Real case (CleanStart, Scandit): LinkedIn's "website" is a news article on another site
def test_linkedin_website_that_is_a_news_article():
    web = FakeWeb(
        {
            GUEST.format(4492249092): li_job("CleanStart", "cleanstart-official", "Customer Experience Manager"),
            COMPANY.format("cleanstart-official"): li_company(
                "https://digitalterminal.in/interview/you-cannot-plan-a-migration-effectively"),
            "https://digitalterminal.in/": site("Digital Terminal - India's tech news", "<p>News</p>" + "x " * 150),
            "https://cleanstart.com/": site("CleanStart", "<p>CleanStart secure images</p>", nav='<a href="/careers">Careers</a>'),
            "https://cleanstart.com/careers": site("Careers at CleanStart", jobs_html("/careers/jobs", [
                "Customer Experience Manager", "Security Engineer", "Account Executive"])),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4492249092/")
    assert r.company_website == "https://cleanstart.com/", r.steps
    assert r.status == "success" and r.job_list_url == "https://cleanstart.com/careers"


def test_cookie_settings_link_is_not_a_careers_link():
    from jobsource.careers import score_link
    from jobsource.fetch import Link
    assert score_link(Link("https://careers.dhl.com/global/en/cookie-settings", "Career Site Cookie Settings"), "dhl.com") < 5


# 38. Real case (Far East Organization): LinkedIn's "website" is an SAP video. The agent must not return SAP's jobs.
def test_unrelated_linkedin_website_is_not_crawled():
    web = FakeWeb(
        {
            GUEST.format(4496081401): li_job("Far East Organization", "far-east-organization", "HR Resourcing Partner"),
            COMPANY.format("far-east-organization"): li_company("https://www.sap.com/videos/1334552"),
            "https://www.sap.com/": site("SAP Software Solutions", "<p>Business software</p>" + "x " * 150,
                                         nav='<a href="https://jobs.sap.com/">Careers</a>'),
            "https://jobs.sap.com/": site("SAP Careers", jobs_html("/job", TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4496081401/")
    assert "sap.com" not in r.job_list_url, r.steps


# 39. Real case (Simplicity): a page that is one job ad is not the list
def test_single_job_ad_is_not_a_list():
    web = FakeWeb(
        {
            GUEST.format(4494519211): li_job("Simplicity networks", "simplicity", "Designer (Mode) mit Fokus Prints"),
            COMPANY.format("simplicity"): li_company("http://simplicity.ag"),
            "https://simplicity.ag/": site("Deine Karriere bei OPUS & someday | Simplicity", "<p>x</p>",
                                           nav='<a href="https://jobs.simplicity.ag/art-director-e-commerce">Mehr erfahren</a>'),
            "https://jobs.simplicity.ag/art-director-e-commerce": site(
                "Art Director E-Commerce, OPUS und someday (m/w/d) | Simplicity",
                '<p>Your tasks</p><a href="https://jobs.simplicity.ag/apply/art-director">Jetzt bewerben</a>'),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4494519211/")
    assert r.job_list_url != "https://jobs.simplicity.ag/art-director-e-commerce" or r.status != "success", r.steps


# 40. Real case (Eitech): several boards on the careers page, none listing the LinkedIn job; never pick an empty one
def test_never_picks_empty_board():
    web = FakeWeb(
        {
            GUEST.format(4494770453): li_job("Eitech SE", "eitech", "Redovisningsekonom"),
            COMPANY.format("eitech"): li_company("http://www.eitech.se"),
            "https://www.eitech.se/": site("Eitech", "<p>x</p>", nav='<a href="https://jobb.eitech.se/">Jobb</a>'),
            "https://jobb.eitech.se/": site("Jobb - Eitech",
                '<a href="https://job-boards.greenhouse.io/etbellarm">ETB</a><a href="https://job-boards.greenhouse.io/eitechgroup">Eitech</a>'),
        },
        json={"https://boards-api.greenhouse.io/v1/boards/etbellarm/jobs": {"jobs": []},
              "https://boards-api.greenhouse.io/v1/boards/eitechgroup/jobs": {"jobs": [{"title": "Elektriker"}] * 19}},
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4494770453/")
    assert r.status == "success" and r.job_list_url == "https://job-boards.greenhouse.io/eitechgroup", r.steps


# 41. Real cases (Mühlbauer, Krankenhaus Düren): umlaut names must still accept LinkedIn's website
def test_umlaut_company_keeps_linkedin_website():
    web = FakeWeb(
        {
            GUEST.format(4497000001): li_job("Krankenhaus Düren", "kh-dueren", "Pflegefachkraft (m/w/d)"),
            COMPANY.format("kh-dueren"): li_company("http://www.artemed-klinikum-dueren.de"),
            "https://www.artemed-klinikum-dueren.de/": site("Artemed Klinikum Düren", "<p>x</p>",
                                                            nav='<a href="/karriere">Karriere</a>'),
            "https://www.artemed-klinikum-dueren.de/karriere": site("Karriere", jobs_html("/karriere/stelle",
                                                                    ["Pflegefachkraft (m/w/d)"] + TITLES)),
        }
    )
    r = run(web, "https://www.linkedin.com/jobs/view/4497000001/")
    assert r.company_website.startswith("https://www.artemed-klinikum-dueren.de"), r.steps
    assert r.status == "success", r.steps
