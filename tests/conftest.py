import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Point the app at a throwaway data folder before any app module is imported,
# so tests never touch a real profile or search history.
os.environ["JOBFINDER_DATA_DIR"] = tempfile.mkdtemp(prefix="jobfinder-tests-")


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    """An empty database for one test."""
    from app import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jobfinder.db")
    db.init()
    return db


@pytest.fixture
def client(fresh_db):
    """The web API, talking to an empty database."""
    from fastapi.testclient import TestClient

    from app import main, search

    search.PROGRESS.clear()
    search.CANCEL.clear()
    return TestClient(main.app)


def make_job(**overrides) -> dict:
    """A stored job, as the sources produce it."""
    from app.sources.common import make_job_id

    job = {
        "sources": "indeed",
        "title": "Software Developer Intern",
        "company": "Acme",
        "location": "Ottawa, ON, Canada",
        "url": "https://example.com/job/1",
        "url_direct": None,
        "date_posted": None,
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "salary_text": None,
        "is_remote": 0,
        "job_type": None,
        "description": "We use Python and SQL.",
    }
    job.update(overrides)
    job["id"] = make_job_id(job["title"], job["company"], job["location"])
    return job
