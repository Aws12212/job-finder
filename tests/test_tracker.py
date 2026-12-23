"""The application tracker: stages, the log of changes, and the numbers shown above the list."""
import sqlite3

import pytest

from app import tracker
from tests.conftest import make_job


@pytest.fixture
def add_job(fresh_db):
    """Stores a job and returns its id."""
    def _add(title):
        job = make_job(title=title)
        fresh_db.upsert_jobs(fresh_db.create_search("week", 168, {}), [job])
        return job["id"]

    return _add


def move(client, job_id, *stages):
    for stage in stages:
        assert client.post(f"/api/jobs/{job_id}/status", json={"status": stage}).status_code == 200


def steps(client, job_id):
    return [(s["from_stage"], s["to_stage"]) for s in client.get(f"/api/jobs/{job_id}").json()["history"]]


def tracked(client):
    return client.get("/api/jobs?view=tracked").json()


# ---------- stages and the log ----------

def test_a_job_keeps_every_stage_it_went_through(client, add_job):
    job_id = add_job("Developer Intern")
    assert steps(client, job_id) == []

    move(client, job_id, "saved", "applied", "interview", "offer")

    assert steps(client, job_id) == [
        ("", "saved"), ("saved", "applied"), ("applied", "interview"), ("interview", "offer")]
    assert all(s["changed_at"] for s in client.get(f"/api/jobs/{job_id}").json()["history"])


def test_every_stage_stays_in_the_list(client, add_job):
    for stage in tracker.STAGES:
        move(client, add_job(f"Job {stage}"), stage)
    add_job("Not tracked")
    move(client, add_job("Hidden"), "hidden")

    assert {j["title"]: j["status"] for j in tracked(client)["jobs"]} == {
        f"Job {stage}": stage for stage in tracker.STAGES}


def test_picking_the_same_stage_again_is_not_logged(client, add_job):
    job_id = add_job("Developer Intern")
    move(client, job_id, "applied", "applied")
    assert steps(client, job_id) == [("", "applied")]


def test_hiding_only_counts_when_it_takes_a_job_off_the_list(client, add_job):
    job_id = add_job("Developer Intern")
    move(client, job_id, "hidden", "")
    assert steps(client, job_id) == []
    move(client, job_id, "applied", "hidden", "")
    assert steps(client, job_id) == [("", "applied"), ("applied", "")]


def test_unknown_stages_and_jobs_are_refused(client, add_job):
    job_id = add_job("Developer Intern")
    assert client.post(f"/api/jobs/{job_id}/status", json={"status": "hired"}).status_code == 400
    assert client.post("/api/jobs/nope/status", json={"status": "applied"}).status_code == 404
    assert steps(client, job_id) == []


def test_finding_a_job_again_keeps_its_stage_and_history(client, fresh_db, add_job):
    job_id = add_job("Developer Intern")
    move(client, job_id, "applied")
    assert add_job("Developer Intern") == job_id  # a later search returns it again
    assert fresh_db.get_job(job_id)["status"] == "applied"
    assert steps(client, job_id) == [("", "applied")]


# ---------- the numbers ----------

def test_numbers(client, add_job):
    move(client, add_job("Saved"), "saved")
    move(client, add_job("Waiting"), "applied")
    move(client, add_job("Talking"), "applied", "interview")
    move(client, add_job("Turned down after an interview"), "applied", "interview", "rejected")
    move(client, add_job("Turned down"), "applied", "rejected")

    numbers = tracked(client)["tracker"]
    assert numbers["by_stage"] == {"saved": 1, "applied": 1, "interview": 1, "offer": 0, "rejected": 2}
    assert (numbers["applied"], numbers["replied"], numbers["interviewed"]) == (4, 3, 2)
    assert numbers["reply_rate"] == 75


def test_a_corrected_mistake_does_not_count_as_a_reply(client, add_job):
    move(client, add_job("Wrong click"), "applied", "interview", "applied")
    numbers = tracked(client)["tracker"]
    assert (numbers["applied"], numbers["replied"], numbers["interviewed"]) == (1, 0, 0)


def test_no_reply_rate_before_the_first_application(client, add_job):
    assert tracked(client)["tracker"]["reply_rate"] is None
    move(client, add_job("Saved"), "saved")
    assert tracked(client)["tracker"]["reply_rate"] is None


# ---------- Start fresh ----------

def clear(client, **options):
    return client.post("/api/history/clear", json=options).json()


def test_start_fresh_keeps_applications_at_every_stage(client, add_job):
    ids = {stage: add_job(f"Job {stage}") for stage in tracker.STAGES}
    for stage, job_id in ids.items():
        move(client, job_id, stage)
    add_job("Not tracked")
    assert client.get("/api/history").json()["saved"] == len(tracker.STAGES)

    assert clear(client, keep_saved=True)["jobs"] == 1

    assert len(tracked(client)["jobs"]) == len(tracker.STAGES)
    assert steps(client, ids["applied"]) == [("", "applied")]


def test_start_fresh_can_delete_applications_with_their_history(client, fresh_db, add_job):
    job_id = add_job("Applied")
    move(client, job_id, "applied")

    clear(client, keep_saved=False)

    assert tracked(client)["jobs"] == []
    assert fresh_db.get_job(job_id) is None
    with fresh_db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM status_changes").fetchone()[0] == 0


# ---------- updating from an older version ----------

def test_jobs_saved_before_the_tracker_existed_are_still_there(client, fresh_db, add_job):
    job_id = add_job("Saved long ago")
    with sqlite3.connect(fresh_db.DB_PATH) as old:  # the database as an older version left it
        old.execute("DROP TABLE status_changes")
        old.execute("UPDATE jobs SET status='saved' WHERE id=?", (job_id,))
    old.close()

    fresh_db.init()  # what starting the new version does

    assert [j["title"] for j in tracked(client)["jobs"]] == ["Saved long ago"]
    assert steps(client, job_id) == []  # the old version didn't record when
    move(client, job_id, "applied")
    assert steps(client, job_id) == [("saved", "applied")]


def test_a_database_from_the_version_with_ai_still_works(client, fresh_db, add_job):
    kept, other = add_job("Applied"), add_job("Has a tailored CV")
    move(client, kept, "applied")
    client.put("/api/profile", json={"titles": ["Software"], "cv_text": "My CV"})
    with sqlite3.connect(fresh_db.DB_PATH) as old:  # what that version also stored
        old.execute("CREATE TABLE tailored (id INTEGER PRIMARY KEY, job_id TEXT, created_at TEXT, result TEXT)")
        old.execute("INSERT INTO tailored VALUES (1, ?, '2026-12-15', '{}')", (other,))
        old.execute("UPDATE settings SET value = json_set(value, '$.cv_structured', json('{\"name\": \"Me\"}'))")
    old.close()

    fresh_db.init()  # what starting the new version does

    profile = client.get("/api/profile").json()
    assert (profile["titles"], profile["cv_text"]) == (["Software"], "My CV")
    assert "cv_structured" not in profile
    assert clear(client, keep_saved=True) == {"searches": 2, "jobs": 1}  # one search per job
    assert [j["id"] for j in tracked(client)["jobs"]] == [kept]
    with fresh_db.connect() as conn:  # not shown any more, but not deleted either
        assert conn.execute("SELECT COUNT(*) FROM tailored").fetchone()[0] == 1
