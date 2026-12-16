"""The web API and background searches, with the job sites replaced by fakes."""
import threading
import time

import pytest

from app import config, search
from tests.conftest import make_job


def wait_until_done(client, search_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/search/{search_id}").json()
        if data["progress"]["status"] != "running":
            return data
        time.sleep(0.05)
    pytest.fail("search did not finish")


def set_profile(client, **fields):
    base = {"titles": ["Developer"], "location": "Ottawa, ON", "country": "canada", "sites": ["indeed"],
            "work_mode": "onsite"}
    base.update(fields)
    response = client.put("/api/profile", json=base)
    assert response.status_code == 200
    return response.json()


# ---------- profile ----------

def test_meta_reports_the_program_version(client):
    meta = client.get("/api/meta").json()
    assert meta["version"] == config.APP_VERSION
    assert any(s["key"] == "linkedin" for s in meta["sites"])


def test_profile_round_trip(client):
    saved = set_profile(client, titles=["Developer", "Security"], required_terms=["Intern"],
                        years_experience="1", experience_months="15", min_salary="45000")
    assert saved["required_terms"] == ["Intern"]
    assert saved["years_experience"] == 1
    assert saved["experience_months"] == 11  # clamped to 0-11
    assert saved["search_queries"] == ["Developer Intern", "Security Intern"]
    assert client.get("/api/profile").json()["min_salary"] == 45000


def test_search_needs_titles(client):
    set_profile(client, titles=[])
    response = client.post("/api/search", json={"period": "week"})
    assert response.status_code == 400
    assert "job title" in response.json()["detail"]


# ---------- searching ----------

def test_search_stores_and_scores_jobs(client, monkeypatch):
    def fake_boards(sites, term, location, distance, country, hours, results, remote):
        return [make_job(title=term), make_job(title="Senior Plumber")], {}  # term is "Developer Intern"

    monkeypatch.setattr(search, "search_boards", fake_boards)
    set_profile(client, required_terms=["Intern"])
    started = client.post("/api/search", json={"period": "week"}).json()
    done = wait_until_done(client, started["search_id"])
    assert done["search"]["status"] == "done"
    jobs = client.get(f"/api/jobs?search_id={started['search_id']}").json()["jobs"]
    by_title = {j["title"]: j for j in jobs}
    assert by_title["Developer Intern"]["filtered"] is None
    assert by_title["Developer Intern"]["is_new"] is True
    assert by_title["Senior Plumber"]["filtered"] == "Title doesn't include “Intern”"


def test_cancel_stops_quickly_and_keeps_what_was_found(client, monkeypatch):
    release = threading.Event()

    def slow_boards(*args):
        release.wait(5)  # a job site that takes a long time
        return [make_job()], {}

    monkeypatch.setattr(search, "search_boards", slow_boards)
    set_profile(client)
    search_id = client.post("/api/search", json={"period": "week"}).json()["search_id"]
    assert client.post("/api/search", json={"period": "week"}).status_code == 400  # one at a time
    t0 = time.time()
    assert client.post(f"/api/search/{search_id}/cancel", json={}).status_code == 200
    done = wait_until_done(client, search_id)
    release.set()
    assert done["search"]["status"] == "cancelled"
    assert time.time() - t0 < 2
    assert client.post(f"/api/search/{search_id}/cancel", json={}).status_code == 400
    # A cancelled search doesn't count as the last search for "Since last search".
    assert client.get("/api/meta").json()["last_search"] is None


def test_search_cut_off_by_a_restart_is_marked_interrupted(client, fresh_db):
    search_id = fresh_db.create_search("week", 168, {})  # left "running", nothing running it
    assert search.progress(search_id)["status"] == "interrupted"
    assert fresh_db.get_search(search_id)["status"] == "interrupted"
    other = fresh_db.create_search("week", 168, {})
    assert fresh_db.mark_interrupted_searches() == 1
    assert fresh_db.get_search(other)["status"] == "interrupted"


def test_restart_never_closes_a_copy_that_is_searching(client):
    assert client.post("/api/shutdown", json={}).status_code == 400  # needs confirmation
    search.PROGRESS[search.key(999)] = {"status": "running"}
    assert client.post("/api/shutdown", json={"confirm": True}).status_code == 409


# ---------- saved jobs, history, Copy for Claude ----------

def test_start_fresh_keeps_saved_jobs(client, fresh_db):
    search_id = fresh_db.create_search("week", 168, {})
    keep, drop = make_job(title="Keep Me"), make_job(title="Drop Me")
    fresh_db.upsert_jobs(search_id, [keep, drop])
    fresh_db.finish_search(search_id, "done", 2, {})
    assert client.post(f"/api/jobs/{keep['id']}/status", json={"status": "saved"}).status_code == 200

    result = client.post("/api/history/clear", json={"keep_saved": True, "keep_tailored": True}).json()
    assert result == {"searches": 1, "jobs": 1, "tailored": 0}
    assert [j["title"] for j in client.get("/api/jobs?view=tracked").json()["jobs"]] == ["Keep Me"]
    assert client.get("/api/history").json()["searches"] == 0


def test_copy_for_claude(client, fresh_db):
    posting = make_job(title="Data Analyst")
    fresh_db.upsert_jobs(fresh_db.create_search("week", 168, {}), [posting])
    assert client.post("/api/claude-prompt", json={"job_ids": [posting["id"]]}).status_code == 400  # no CV yet
    client.put("/api/profile", json={"cv_text": "Jordan Rivera, analyst with SQL experience."})
    message = client.post("/api/claude-prompt", json={"job_ids": [posting["id"]]}).json()["prompt"]
    assert "Data Analyst" in message and "Jordan Rivera" in message
    too_many = client.post("/api/claude-prompt", json={"job_ids": [posting["id"]] * 6})
    assert too_many.status_code == 400
