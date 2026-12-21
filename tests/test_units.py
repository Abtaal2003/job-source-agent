import pytest

from jobsource.ats import find_ats_urls, match_ats
from jobsource.careers import score_link
from jobsource.fetch import Link, Page
from jobsource.linkedin import parse_company_website, parse_job_id, parse_job_page
from jobsource.verify import check_job_list
from jobsource.website import from_apply_url, name_matches_domain
from tests.fakeweb import li_company, li_job


@pytest.mark.parametrize("url,ats,board", [
    ("https://jobs.ashbyhq.com/harvey?utm_source=58AzKxpoq0", "ashby", "https://jobs.ashbyhq.com/harvey"),
    ("https://jobs.ashbyhq.com/harvey/7d1a-uuid/application", "ashby", "https://jobs.ashbyhq.com/harvey"),
    ("https://boards.greenhouse.io/stripe/jobs/123", "greenhouse", "https://job-boards.greenhouse.io/stripe"),
    ("https://boards.greenhouse.io/embed/job_board?for=airbnb&b=x", "greenhouse", "https://job-boards.greenhouse.io/airbnb"),
    ("https://job-boards.eu.greenhouse.io/wolt/jobs/9", "greenhouse", "https://job-boards.eu.greenhouse.io/wolt"),
    ("https://jobs.lever.co/netflix/abc-123/apply", "lever", "https://jobs.lever.co/netflix"),
    ("https://jobs.eu.lever.co/supercell", "lever", "https://jobs.eu.lever.co/supercell"),
    ("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/US-CA/Engineer_JR1",
     "workday", "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"),
    ("https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", "workday", "https://acme.wd1.myworkdayjobs.com/Careers"),
    ("https://apply.workable.com/huggingface/j/ABC123/", "workable", "https://apply.workable.com/huggingface/"),
    ("https://apply.workable.com/api/v1/widget/accounts/foo", "workable", "https://apply.workable.com/foo/"),
    ("https://jobs.smartrecruiters.com/Visa/7440000", "smartrecruiters", "https://careers.smartrecruiters.com/Visa"),
    ("https://reaktor.recruitee.com/o/designer", "recruitee", "https://reaktor.recruitee.com/"),
    ("https://futurice.teamtailor.com/jobs/123-dev", "teamtailor", "https://futurice.teamtailor.com/jobs"),
    ("https://acme.bamboohr.com/careers/55", "bamboohr", "https://acme.bamboohr.com/careers"),
    ("https://kiwi.jobs.personio.de/job/1", "personio", "https://kiwi.jobs.personio.de/"),
    ("https://ats.rippling.com/acme/jobs/1", "rippling", "https://ats.rippling.com/acme/jobs"),
    ("https://join.com/companies/acme/123-dev", "join", "https://join.com/companies/acme"),
])
def test_match_ats(url, ats, board):
    m = match_ats(url)
    assert m is not None and m.ats == ats and m.board_url == board


@pytest.mark.parametrize("url", [
    "https://www.greenhouse.io/", "https://lever.co/", "https://www.workday.com/en-us/products.html",
    "https://example.com/careers", "https://www.linkedin.com/company/x/jobs", "https://app.recruitee.com/",
])
def test_not_ats(url):
    assert match_ats(url) is None


def test_find_ats_urls_in_scripts_and_json():
    html = ('<script>window.__DATA__={"careers":"https:\\/\\/jobs.ashbyhq.com\\/linear"}</script>'
            '<script src="https://boards.greenhouse.io/embed/job_board/js?for=figma"></script>')
    found = {match_ats(u).board_url for u in find_ats_urls(html)}
    assert found == {"https://jobs.ashbyhq.com/linear", "https://job-boards.greenhouse.io/figma"}


@pytest.mark.parametrize("url,jid", [
    ("https://www.linkedin.com/jobs/view/4427787182/", "4427787182"),
    ("https://www.linkedin.com/jobs/view/software-engineer-at-harvey-4427787182?trk=x", "4427787182"),
    ("https://www.linkedin.com/jobs/search/?currentJobId=4427787182&keywords=ai", "4427787182"),
    ("https://fi.linkedin.com/jobs/view/4427787182", "4427787182"),
    ("4427787182", "4427787182"),
])
def test_parse_job_id(url, jid):
    assert parse_job_id(url) == jid


def test_parse_linkedin_job_and_company():
    p = Page("u", "u", 200, li_job("Harvey", "harvey-ai", "Engineer", "https://jobs.ashbyhq.com/harvey/1?a=b"))
    j = parse_job_page(p, "1")
    assert (j.company_name, j.company_linkedin_url) == ("Harvey", "https://www.linkedin.com/company/harvey-ai")
    assert j.apply_url == "https://jobs.ashbyhq.com/harvey/1?a=b"
    c = Page("u", "u", 200, li_company("https://www.harvey.ai"))
    assert parse_company_website(c) == "https://www.harvey.ai"


def test_parse_job_from_json_ld_only():
    html = ('<html><script type="application/ld+json">{"@type":"JobPosting","title":"PM","hiringOrganization":'
            '{"@type":"Organization","name":"Linear","sameAs":"https://www.linkedin.com/company/linearapp"}}'
            '</script></html>')
    j = parse_job_page(Page("u", "u", 200, html), "1")
    assert j.company_name == "Linear" and j.company_linkedin_url.endswith("/company/linearapp")


def test_score_link_prefers_careers():
    d = "acme.com"
    good = score_link(Link("https://acme.com/careers", "Careers", "footer"), d)
    listing = score_link(Link("https://acme.com/careers/open-positions", "View open positions"), d)
    blog = score_link(Link("https://acme.com/blog/careers-advice", "Career advice"), d)
    social = score_link(Link("https://www.linkedin.com/company/acme/jobs", "Jobs"), d)
    other = score_link(Link("https://acme.com/pricing", "Pricing"), d)
    assert listing > good > 10 > other and blog < 5 and social < 0


def test_check_job_list():
    jobs = "".join(f'<a href="/jobs/role-{i}">Senior Engineer {i}</a>' for i in range(4))
    assert check_job_list(Page("https://a.com/jobs", "https://a.com/jobs", 200, f"<html>{jobs}</html>")).is_list
    culture = '<html><h1>Life at A</h1><a href="/about">About</a><a href="/blog">Blog</a></html>'
    assert not check_job_list(Page("https://a.com/c", "https://a.com/c", 200, culture)).is_list
    empty = "<html><h1>Open positions</h1><p>There are no open positions right now.</p></html>"
    assert check_job_list(Page("https://a.com/j", "https://a.com/j", 200, empty)).is_list


def test_website_helpers():
    assert from_apply_url("https://careers.initech.com/job/1") == "https://initech.com/"
    assert from_apply_url("https://boards.greenhouse.io/acme/jobs/1") == ""
    assert name_matches_domain("Harvey AI Inc.", "https://www.harvey.ai")
    assert name_matches_domain("Umbrella Corporation", "https://umbrella-corp.com")
    assert not name_matches_domain("Harvey", "https://wikipedia.org")


def test_company_website_with_hidden_label_and_no_href():
    html = ('<div data-test-id="about-us__website"><dt>Website</dt><dd>'
            '<span>harvey.ai</span><span class="sr-only">External link for Harvey</span></dd></div>')
    assert parse_company_website(Page("u", "u", 200, html)) == "https://harvey.ai"


def test_company_link_fallback_prefers_named_company():
    html = ('<html><head><meta property="og:title" content="Harvey hiring Engineer in NYC | LinkedIn"></head><body>'
            '<a href="https://www.linkedin.com/company/acme?trk=similar">Acme</a>'
            '<a href="https://www.linkedin.com/company/harvey-ai?trk=x">Harvey</a></body></html>')
    j = parse_job_page(Page("u", "u", 200, html), "1")
    assert j.company_name == "Harvey" and j.company_linkedin_url == "https://www.linkedin.com/company/harvey-ai"


def test_decode_bing():
    import base64

    from jobsource.website import _decode_bing
    enc = "a1" + base64.urlsafe_b64encode(b"https://example.org/x?y=1").decode().rstrip("=")
    assert _decode_bing(f"https://www.bing.com/ck/a?!&&p=abc&u={enc}&ntb=1") == "https://example.org/x?y=1"


def test_sampler_parses_search_cards():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "sampler", Path(__file__).parents[1] / "scripts" / "sample_linkedin_urls.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    html = ('<li><div class="base-card base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:4427787182">'
            '<a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/engineer-at-harvey-4427787182?trk=x"></a>'
            '<h3 class="base-search-card__title">Engineer</h3><h4 class="base-search-card__subtitle">'
            '<a href="https://www.linkedin.com/company/harvey-ai?trk=x">Harvey</a></h4></div></li>')
    assert mod.parse_search_page(html) == [("4427787182", "Harvey")]


def test_domain_candidates():
    from jobsource.website import domain_candidates
    c = domain_candidates("YourProject GmbH", "https://de.linkedin.com/company/yourproject-gmbh")
    assert c[:2] == ["https://yourproject.de/", "https://yourproject.com/"]
    c = domain_candidates("AF Selection", "https://uk.linkedin.com/company/af-selection")
    assert c[0] == "https://afselection.co.uk/" and "https://af-selection.co.uk/" in c


def test_search_result_parsing_ignores_non_results():
    from jobsource.website import result_urls
    html = ('<a href="https://www.bing.com/account">Sign in</a><a href="https://example.org/ad">Ad</a>'
            '<li class="b_algo"><h2><a href="https://www.acme.com/">Acme</a></h2></li>')
    assert result_urls(Page("https://www.bing.com/search", "https://www.bing.com/search", 200, html), "bing") == [
        "https://www.acme.com/"]


def test_bing_cite_fallback():
    from jobsource.website import result_urls
    html = '<ol id="b_results"><li class="b_algo"><div><cite>https://www.afselection.co.uk › jobs</cite></div></li></ol>'
    assert result_urls(Page("https://www.bing.com/search", "https://www.bing.com/search", 200, html), "bing") == [
        "https://www.afselection.co.uk/jobs"]


def test_careers_text_without_job_links_is_not_a_list():
    html = ("<html><h1>Careers</h1><p>Join our team! We're hiring. See open roles.</p>"
            "<p>Quotes from Senior Software Engineer, Product Designer, Data Scientist and Legal Engineer.</p></html>")
    assert not check_job_list(Page("https://a.com/careers", "https://a.com/careers", 200, html)).is_list


def test_title_in_list():
    from jobsource.verify import title_in_list
    assert title_in_list("Angular-Entwickler (m/w/d)", ["Angular-Entwickler", "Backend"])
    assert title_in_list("Deal Operations Analyst", ["Deal Operations Analyst - NYC"])
    assert not title_in_list("Senior Lead Recruiter", ["Barista", "Chef"])


def test_nhs_and_trac_ats():
    m = match_ats("https://www.jobs.nhs.uk/candidate/search/results?employerName=Some%20Trust#top")
    assert m and m.ats == "nhs_jobs" and "#" not in m.board_url
    m = match_ats("https://somertrust.trac.jobs/job/123")
    assert m and m.ats == "trac" and m.board_url == "https://somertrust.trac.jobs/"


def test_ats_service_hosts_are_not_company_boards():
    # Real case (Sprints & Sneakers): Recruitee's analytics script host is not a job board
    assert match_ats("https://careers-analytics.recruitee.com/script.js") is None
    # Real case (LVIS): a Workable job link /j/<code> has no company slug in it
    assert match_ats("https://apply.workable.com/j/4F2A9C1B7E") is None
    assert match_ats("https://apply.workable.com/lsh-auto-1/").board_url == "https://apply.workable.com/lsh-auto-1/"


def test_job_titles_from_json():
    from jobsource.jobfeed import job_titles_from_json
    shopee_like = {"data": {"job_list": [{"job_id": 1, "job_name": "Software Engineer - ShopeePay", "location": "SG"},
                                         {"job_id": 2, "job_name": "Data Analyst", "location": "SG"},
                                         {"job_id": 3, "job_name": "Product Manager", "location": "SG"}]}}
    assert job_titles_from_json(shopee_like)[0] == "Software Engineer - ShopeePay"
    gh_like = {"jobs": [{"id": 1, "title": "Backend Engineer", "location": {"name": "Berlin"}, "absolute_url": "u"},
                        {"id": 2, "title": "Designer", "location": {"name": "Berlin"}, "absolute_url": "u"}]}
    assert len(job_titles_from_json(gh_like)) == 2
    # not jobs: products, teams, offices
    products = {"items": [{"id": 1, "name": "Red Shoe", "category": "shoes"}, {"id": 2, "name": "Blue Hat", "category": "hats"},
                          {"id": 3, "name": "Scarf", "category": "acc"}]}
    teams = [{"id": 1, "name": "Engineering", "slug": "eng"}, {"id": 2, "name": "Marketing & Brand", "slug": "mkt"},
             {"id": 3, "name": "People", "slug": "people"}]
    assert job_titles_from_json(products) == [] and job_titles_from_json(teams) == []


def test_zero_job_board_is_rejected_and_short_slugs_ignored():
    import asyncio
    from jobsource.ats import AtsMatch
    from jobsource.verify import verify_ats
    from tests.fakeweb import FakeWeb
    web = FakeWeb({}, json={"https://api.smartrecruiters.com/v1/companies/acmeclinic/postings?limit=100":
                            {"totalFound": 0, "content": []}})
    v = asyncio.run(verify_ats(web, AtsMatch("smartrecruiters", "acmeclinic", "https://careers.smartrecruiters.com/acmeclinic")))
    assert not v.ok  # Krankenhaus Dueren case: an empty board can't be where an open LinkedIn job is posted
    assert match_ats("https://careers.smartrecruiters.com/ni") is None
    assert match_ats("https://harmanglobal.avature.net/talentcommunity").board_url == "https://harmanglobal.avature.net/careers"


def test_umlauts_and_distinctive_tokens():
    from jobsource.website import distinctive_token_in, fold, name_matches_domain, name_matches_page
    assert fold("Mühlbauer Düren") == "muehlbauer dueren"
    assert name_matches_domain("Mühlbauer Group", "http://www.muehlbauer.de")
    assert name_matches_page("Mühlbauer Group", "Mühlbauer Group | Home", "")
    assert distinctive_token_in("Krankenhaus Düren", "www.artemed-klinikum-dueren.de")
    assert not distinctive_token_in("Far East Organization", "www.sap.com", "SAP Software Solutions")


def test_linkedin_slug_tld_hint_comes_first():
    from jobsource.website import domain_candidates
    c = domain_candidates("Harvey", "https://www.linkedin.com/company/harvey-ai")
    assert c[0] == "https://harvey.ai/"
