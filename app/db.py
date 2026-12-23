"""SQLite storage: profile, search history and jobs seen."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH
from .tracker import STAGES

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS searches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    period      TEXT NOT NULL,
    hours       INTEGER,
    status      TEXT NOT NULL,
    total       INTEGER DEFAULT 0,
    errors      TEXT DEFAULT '{}',
    params      TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    sources         TEXT NOT NULL,
    title           TEXT NOT NULL,
    company         TEXT,
    location        TEXT,
    url             TEXT,
    url_direct      TEXT,
    date_posted     TEXT,
    salary_min      REAL,
    salary_max      REAL,
    salary_currency TEXT,
    salary_text     TEXT,
    is_remote       INTEGER,
    job_type        TEXT,
    description     TEXT,
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS search_results (
    search_id INTEGER NOT NULL,
    job_id    TEXT NOT NULL,
    PRIMARY KEY (search_id, job_id)
);
-- The application tracker's log: one row per stage change, added and never edited, so a job's
-- rows are its timeline. An empty stage means "not tracked" (before saving, or after removing).
CREATE TABLE IF NOT EXISTS status_changes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     TEXT NOT NULL,
    from_stage TEXT NOT NULL,
    to_stage   TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS status_changes_by_job ON status_changes(job_id);
"""

# SQL for "this job is being tracked". STAGES is a constant, so there is no user input in it.
TRACKED = f"status IN ({', '.join(repr(s) for s in STAGES)})"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# The public demo has one database per visitor. A context variable follows each request (also into
# the threads that serve it), so two visitors' requests can't see each other's choice.
_using: ContextVar[Path | None] = ContextVar("database", default=None)


def current_path() -> Path:
    """The database in use: normally the only one, in the public demo the visitor's."""
    return _using.get() or DB_PATH


@contextmanager
def using(path: Path) -> Iterator[None]:
    token = _using.set(path)
    try:
        yield
    finally:
        _using.reset(token)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    with _lock:
        conn = sqlite3.connect(current_path())
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


# ---------- settings / profile ----------

DEFAULT_PROFILE: dict[str, Any] = {
    "cv_text": "",
    "cv_filename": "",
    "titles": [],            # a job title must match at least one of these
    "required_terms": [],    # ...and contain every one of these words (e.g. "Intern")
    "skills": [],
    "years_experience": None,
    "experience_months": None,  # 0-11, on top of years_experience
    "location": "",
    "country": "usa",
    "distance": 25,
    "work_mode": "both",  # onsite | remote | both
    "min_salary": None,
    "salary_interval": "yearly",  # yearly | monthly | hourly
    "hide_no_salary": False,
    "exclude_keywords": [],
    "sites": ["indeed", "linkedin", "glassdoor"],
    "company_pages": [],
    "results_per_site": 25,
}


def get_setting(key: str, default: Any = None) -> Any:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


def get_profile() -> dict[str, Any]:
    stored = get_setting("profile", {}) or {}
    # Only settings this version knows: an older one may have stored others.
    return {**DEFAULT_PROFILE, **{k: v for k, v in stored.items() if k in DEFAULT_PROFILE}}


def save_profile(profile: dict[str, Any]) -> dict[str, Any]:
    merged = {**get_profile(), **{k: v for k, v in profile.items() if k in DEFAULT_PROFILE}}
    set_setting("profile", merged)
    return merged


# ---------- searches ----------

def create_search(period: str, hours: int | None, params: dict) -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO searches(started_at, period, hours, status, params) VALUES(?,?,?,?,?)",
            (now_iso(), period, hours, "running", json.dumps(params)),
        )
        return int(cur.lastrowid)


def finish_search(search_id: int, status: str, total: int, errors: dict) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE searches SET finished_at=?, status=?, total=?, errors=? WHERE id=?",
            (now_iso(), status, total, json.dumps(errors), search_id),
        )


def mark_interrupted_searches() -> int:
    """At startup nothing can be running yet, so any search still marked running was cut off
    when the app was closed or restarted."""
    with connect() as conn:
        return conn.execute(
            "UPDATE searches SET status='interrupted', finished_at=? WHERE status='running'", (now_iso(),)
        ).rowcount


def get_search(search_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM searches WHERE id=?", (search_id,)).fetchone()
    return _search_row(row) if row else None


def list_searches(limit: int = 20) -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM searches ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_search_row(r) for r in rows]


def last_completed_search() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM searches WHERE status IN ('done','partial') ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return _search_row(row) if row else None


def _search_row(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["errors"] = json.loads(d.get("errors") or "{}")
    d["params"] = json.loads(d.get("params") or "{}")
    return d


# ---------- jobs ----------

JOB_FIELDS = (
    "sources", "title", "company", "location", "url", "url_direct", "date_posted",
    "salary_min", "salary_max", "salary_currency", "salary_text", "is_remote",
    "job_type", "description",
)


def upsert_jobs(search_id: int, jobs: list[dict]) -> None:
    ts = now_iso()
    with connect() as conn:
        for job in jobs:
            existing = conn.execute(
                "SELECT sources, description FROM jobs WHERE id=?", (job["id"],)
            ).fetchone()
            if existing:
                sources = sorted(set(existing["sources"].split(",")) | set(job["sources"].split(",")))
                desc = job.get("description") or ""
                if len(existing["description"] or "") > len(desc):
                    desc = existing["description"]
                conn.execute(
                    "UPDATE jobs SET sources=?, description=?, last_seen=?, "
                    "salary_min=COALESCE(?, salary_min), salary_max=COALESCE(?, salary_max), "
                    "salary_currency=COALESCE(?, salary_currency), salary_text=COALESCE(?, salary_text), "
                    "date_posted=COALESCE(date_posted, ?) WHERE id=?",
                    (",".join(sources), desc, ts, job.get("salary_min"), job.get("salary_max"),
                     job.get("salary_currency"), job.get("salary_text"), job.get("date_posted"), job["id"]),
                )
            else:
                cols = ("id",) + JOB_FIELDS + ("first_seen", "last_seen")
                vals = [job.get(c) for c in ("id",) + JOB_FIELDS] + [ts, ts]
                conn.execute(
                    f"INSERT INTO jobs({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals
                )
            conn.execute(
                "INSERT OR IGNORE INTO search_results(search_id, job_id) VALUES(?, ?)",
                (search_id, job["id"]),
            )


def jobs_for_search(search_id: int) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT j.* FROM jobs j JOIN search_results r ON r.job_id = j.id WHERE r.search_id=?",
            (search_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def tracked_jobs() -> list[dict]:
    """Every job in the application tracker, each with its history."""
    with connect() as conn:
        rows = conn.execute(f"SELECT * FROM jobs WHERE {TRACKED} ORDER BY last_seen DESC").fetchall()
        history: dict[str, list[dict]] = {}
        for step in conn.execute("SELECT * FROM status_changes ORDER BY id"):
            history.setdefault(step["job_id"], []).append(_step(step))
    return [{**dict(r), "history": history.get(r["id"], [])} for r in rows]


def job_history(job_id: str) -> list[dict]:
    """A job's stage changes, oldest first."""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM status_changes WHERE job_id=? ORDER BY id", (job_id,)).fetchall()
    return [_step(r) for r in rows]


def _step(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in ("from_stage", "to_stage", "changed_at")}


def get_job(job_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def history_counts() -> dict:
    with connect() as conn:
        one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "searches": one("SELECT COUNT(*) FROM searches"),
            "jobs": one("SELECT COUNT(*) FROM jobs"),
            "saved": one(f"SELECT COUNT(*) FROM jobs WHERE {TRACKED}"),
        }


def clear_history(keep_saved: bool) -> dict:
    """Start fresh: forget past searches and the jobs they found. The profile and CV stay.
    Tracked jobs (saved, applied, ...) are kept when asked, with their timelines."""
    with connect() as conn:
        conn.execute("DELETE FROM search_results")
        searches = conn.execute("DELETE FROM searches").rowcount
        jobs = conn.execute("DELETE FROM jobs" + (f" WHERE NOT ({TRACKED})" if keep_saved else "")).rowcount
        conn.execute("DELETE FROM status_changes WHERE job_id NOT IN (SELECT id FROM jobs)")
    return {"searches": searches, "jobs": jobs}


def set_job_status(job_id: str, status: str, at: str | None = None) -> bool:
    """Move a job to a stage (or '' / 'hidden'), logging the change if it touches the tracker.
    Both writes are in one transaction, so the status and its log can't disagree.
    Returns False if there is no such job. `at` is only for sample data."""
    with connect() as conn:
        row = conn.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return False
        conn.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
        # Hiding a job isn't a stage: to the tracker, hidden and untracked are the same.
        before, after = (s if s in STAGES else "" for s in (row["status"], status))
        if before != after:
            conn.execute(
                "INSERT INTO status_changes(job_id, from_stage, to_stage, changed_at) VALUES(?,?,?,?)",
                (job_id, before, after, at or now_iso()),
            )
    return True
