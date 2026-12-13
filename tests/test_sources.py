"""Job sources: remote detection, company career pages, job boards, de-duplication."""
import math
from datetime import date

import pandas as pd
import pytest

from app.sources import boards
from app.sources.common import annualize, looks_remote, make_job_id
from app.sources.company_pages import _workday_days_ago, detect, location_ok, remote_open_to_me


@pytest.mark.parametrize(
    "location, title, description, expected",
    [
        ("Remote, Canada", "Software Engineering Intern", "", True),
        ("Toronto, ON", "Remote IT Support Intern", "", True),
        ("Toronto, ON", "Intern", "This position is fully remote.", True),
        ("Toronto, ON", "Intern", "This is a remote position open to students", True),
        ("Montreal, QC", "Stagiaire", "Poste en télétravail complet", True),
        ("Toronto, ON", "Intern", "Hybrid, 3 days in office", False),
        ("Toronto, ON", "Intern", "Remote Position: Hybrid", False),  # bug fix
        ("Toronto, ON", "Intern", "You can work from home 2 days a week", False),
        ("Vancouver, BC", "Intern", "Experience with remote access tools", False),
        # The role is hybrid; the remote line is company boilerplate.
        ("Toronto, ON", "IT Service Desk Co-op",
         "This role is hybrid with 2-3 days in-office. Enjoy the flexibility to work remotely or at any of our offices.", False),
        ("", "Software Engineer Intern", "Work Location: Remote", True),
        ("Toronto, ON", "Intern", "This role is fully remote. Our product runs on hybrid cloud.", True),
        ("Toronto, ON", "Intern", "We build hybrid cloud tools. This is a remote position open to students.", True),
    ],
)
def test_looks_remote(location, title, description, expected):
    assert looks_remote(location, title, description) is expected


def test_same_job_on_several_sites_gets_one_id():
    a = make_job_id("Data Analyst", "Acme Inc.", "Toronto, ON")
    b = make_job_id("Data  Analyst", "ACME Inc", "Toronto, Ontario, Canada")
    assert a == b
    assert a != make_job_id("Data Analyst", "Acme Inc.", "Ottawa, ON")


def test_annualize():
    assert annualize(25, "hourly") == 52000
    assert annualize(5000, "monthly") == 60000
    assert annualize(None, "hourly") is None


# ---------- company career pages ----------

@pytest.mark.parametrize(
    "url, kind, name",
    [
        ("https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite", "workday", "nvidia"),
        ("https://acme.wd1.myworkdayjobs.com/en-US/Careers/job/123", "workday", "acme"),
        ("https://job-boards.greenhouse.io/stripe", "greenhouse", "stripe"),
        ("https://boards.greenhouse.io/embed/job_board?for=figma", "greenhouse", "figma"),
        ("https://jobs.lever.co/palantir", "lever", "palantir"),
        ("https://jobs.eu.lever.co/acme", "lever", "acme"),
        ("jobs.ashbyhq.com/openai", "ashby", "openai"),
    ],
)
def test_detect_career_pages(url, kind, name):
    page = detect(url)
    assert page["type"] == kind
    assert page["name"] == name


def test_detect_rejects_other_links():
    assert detect("https://example.com/careers") is None
    assert detect("") is None


def test_workday_lang_and_eu_lever_details():
    assert detect("https://acme.wd1.myworkdayjobs.com/en-US/Careers")["lang"] == "en-US"
    assert detect("https://jobs.eu.lever.co/acme")["api"] == "https://api.eu.lever.co"


@pytest.mark.parametrize(
    "text, days",
    [("Posted Today", 0), ("Posted Yesterday", 1), ("Posted 3 Days Ago", 3), ("Posted 30+ Days Ago", 31), ("", None)],
)
def test_workday_posted_on(text, days):
    assert _workday_days_ago(text) == days


def test_remote_jobs_must_be_open_to_your_country():
    canada = {"country": "canada", "location": "Toronto, ON", "work_mode": "both"}
    assert remote_open_to_me("Remote", canada)
    assert remote_open_to_me("Remote - Canada", canada)
    assert not remote_open_to_me("US, Remote", canada)
    assert location_ok("Toronto, CA", False, canada)
    assert not location_ok("San Francisco; New York City", True, canada)


# ---------- job boards ----------

def board_row(title, location, is_remote=False, **kw):
    return {
        "site": "linkedin", "title": title, "company": "Acme", "job_url": "https://example.com/j",
        "job_url_direct": None, "location": location, "date_posted": date(2026, 11, 10), "job_type": None,
        "interval": None, "min_amount": math.nan, "max_amount": math.nan, "currency": None,
        "is_remote": is_remote, "description": kw.get("description", ""),
    }


def fake_scrape(rows):
    def scrape_jobs(**kwargs):
        df = pd.DataFrame(rows)
        df.attrs = {"errors": {}}
        return df
    return scrape_jobs


def test_board_rows_are_converted(monkeypatch):
    import jobspy

    rows = [board_row("Data Analyst", {"city": "Ottawa", "state": "ON", "country": "canada"})]
    monkeypatch.setattr(jobspy, "scrape_jobs", fake_scrape(rows))
    jobs, errors = boards.search_boards(["linkedin"], "Data Analyst", "Ottawa, ON", 25, "canada", 168, 10, False)
    assert errors == {}
    assert jobs[0]["location"] == "Ottawa, ON"
    assert jobs[0]["date_posted"] == "2026-11-10"
    assert jobs[0]["salary_min"] is None  # NaN becomes "not listed"


def test_remote_search_drops_office_jobs_in_other_cities(monkeypatch):
    import jobspy

    rows = [
        board_row("Software Intern", {"city": "Toronto", "state": "ON"}),  # office job: dropped
        board_row("Software Intern", {"city": "Vancouver", "state": "BC"}, description="This role is fully remote."),
        board_row("IT Intern", {"city": "Ottawa", "state": "ON"}),  # in your city: kept
    ]
    monkeypatch.setattr(jobspy, "scrape_jobs", fake_scrape(rows))
    jobs, _ = boards.search_boards(["linkedin"], "Software Intern", "Ottawa, ON", 25, "canada", 168, 10, True)
    assert sorted(j["location"] for j in jobs) == ["Ottawa, ON", "Vancouver, BC"]


def test_zip_recruiter_only_outside_usa_and_canada_is_skipped(monkeypatch):
    import jobspy

    monkeypatch.setattr(jobspy, "scrape_jobs", lambda **kw: pytest.fail("should not search"))
    assert boards.search_boards(["zip_recruiter"], "Analyst", "London", 25, "uk", 168, 10, False) == ([], {})
