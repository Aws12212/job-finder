"""Demo mode: sample data, offline searches, no AI."""
import pytest

from app import demo
from tests.test_api import wait_until_done


@pytest.fixture
def demo_client(client, monkeypatch):
    import jobspy

    monkeypatch.setenv("JOBFINDER_DEMO", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-used")
    monkeypatch.setattr(demo, "DELAY", (0, 0))
    monkeypatch.setattr(jobspy, "scrape_jobs", lambda **kw: pytest.fail("the demo must not search online"))
    demo.seed()
    return client


def test_demo_starts_with_a_profile_results_and_a_tailored_cv(demo_client):
    meta = demo_client.get("/api/meta").json()
    assert meta["demo"] is True
    assert meta["ai_enabled"] is False  # never spends API credit, even with a key set
    profile = demo_client.get("/api/profile").json()
    assert profile["required_terms"] == ["Intern / Co-op"]
    jobs = demo_client.get("/api/jobs").json()["jobs"]
    assert len(jobs) == len(demo.JOBS)
    assert len(demo_client.get("/api/tailored").json()) == 1


def test_demo_has_applications_at_different_stages(demo_client):
    data = demo_client.get("/api/jobs?view=tracked").json()
    assert data["tracker"]["by_stage"] == {"saved": 2, "applied": 1, "interview": 1, "offer": 0, "rejected": 1}
    assert data["tracker"]["reply_rate"] == 67
    for job in data["jobs"]:
        assert job["filtered"] is None, f"{job['title']} should fit the sample profile"
        dates = [step["changed_at"] for step in job["history"]]
        assert dates == sorted(dates) and dates[0] >= job["date_posted"]
    # They came from an earlier search, so they aren't in the latest results.
    latest = {j["id"] for j in demo_client.get("/api/jobs").json()["jobs"]}
    assert {j["id"] for j in data["jobs"] if j["status"] != "saved"}.isdisjoint(latest)


def test_demo_search_works_offline_and_finds_new_jobs(demo_client):
    search_id = demo_client.post("/api/search", json={"period": "week"}).json()["search_id"]
    assert wait_until_done(demo_client, search_id)["search"]["status"] == "done"
    jobs = {j["title"]: j for j in demo_client.get(f"/api/jobs?search_id={search_id}").json()["jobs"]}
    general = jobs["Engineering Intern"]  # general title, software description
    assert general["filtered"] is None and general["title_from_description"] >= 3
    assert jobs["Hardware Validation Intern"]["filtered"] == "Title doesn't match what you're looking for"
    assert jobs["Senior Software Developer"]["filtered"] == "Title contains “Senior”"
    # The Toronto office job the "remote" search returned is caught by the remote check.
    assert jobs["Software Engineer Intern"]["filtered"] == "Not in your area, and not remote"


def test_demo_refuses_api_keys(demo_client):
    assert demo_client.post("/api/apikey", json={"key": "sk-ant-x"}).status_code == 400
