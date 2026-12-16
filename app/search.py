"""Runs a search in the background across job boards and company career pages."""
from __future__ import annotations

import math
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db, demo
from .config import demo_mode
from .matching import search_queries
from .sources.boards import BOARD_SITES, search_boards
from .sources.company_pages import detect, fetch_company

PERIODS = {"day": 24, "week": 168, "month": 720}
MAX_TITLES = 6
MAX_RUNNING = 20  # searches at once, over all visitors of the public demo

# A search is known by its database and its id: in the public demo every visitor has a search 1.
Key = tuple[Path, int]
PROGRESS: dict[Key, dict] = {}  # live progress (status, done, total, log)
CANCEL: dict[Key, threading.Event] = {}  # set when the person cancels the search


def key(search_id: int) -> Key:
    return db.current_path(), search_id


def is_running(path: Path | None = None) -> bool:
    """Whether a search is running for this database (by default the current one)."""
    path = path or db.current_path()
    return any(k[0] == path and p.get("status") == "running" for k, p in list(PROGRESS.items()))


def forget(path: Path | None = None) -> None:
    """Drop the progress of this database's searches."""
    path = path or db.current_path()
    for k in [k for k in PROGRESS if k[0] == path]:
        PROGRESS.pop(k, None)
        CANCEL.pop(k, None)


def resolve_period(period: str) -> tuple[int, str]:
    """Return (hours_back, human description)."""
    if period in PERIODS:
        return PERIODS[period], {"day": "last 24 hours", "week": "last week", "month": "last month"}[period]
    if period == "since_last":
        last = db.last_completed_search()
        if not last:
            return PERIODS["week"], "last week (no earlier search yet)"
        started = datetime.fromisoformat(last["started_at"])
        hours = math.ceil((datetime.now(timezone.utc) - started).total_seconds() / 3600) + 1
        hours = max(1, min(hours, PERIODS["month"]))
        return hours, f"since your last search ({started.astimezone().strftime('%b %d, %H:%M')})"
    raise ValueError(f"Unknown period: {period}")


def cutoff_date(hours: int):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).date()


def start_search(period: str) -> dict:
    profile = db.get_profile()
    if is_running():
        raise ValueError("A search is already running. Wait for it to finish.")
    if sum(p.get("status") == "running" for p in list(PROGRESS.values())) >= MAX_RUNNING:
        raise ValueError("The demo is busy right now. Try again in a minute.")
    # Each query is one title plus any must-have words, e.g. "Developer Intern".
    titles = search_queries(profile)[:MAX_TITLES]
    sites = [s for s in profile.get("sites") or [] if s in BOARD_SITES]
    pages = [u for u in profile.get("company_pages") or [] if detect(u)]
    if not titles:
        raise ValueError("Add at least one job title or must-have word (Profile & CV).")
    if not sites and not pages:
        raise ValueError("Pick at least one job site or add a company careers page (Profile tab).")
    if sites and not (profile.get("location") or "").strip() and profile.get("work_mode") != "remote":
        raise ValueError("Add your city in the Profile tab (or choose remote-only).")

    hours, label = resolve_period(period)
    params = {"titles": titles, "sites": sites, "company_pages": pages, "location": profile.get("location"),
              "country": profile.get("country"), "work_mode": profile.get("work_mode"), "label": label}
    search_id = db.create_search(period, hours, params)
    PROGRESS[key(search_id)] = {"status": "running", "done": 0, "total": 0, "log": [f"Searching {label}…"]}
    CANCEL[key(search_id)] = threading.Event()
    # A new thread doesn't know which database this request uses unless it's given the context.
    threading.Thread(target=copy_context().run, args=(_run, search_id, profile, titles, sites, pages, hours),
                     daemon=True).start()
    return {"search_id": search_id, "hours": hours, "label": label}


def _run(search_id: int, profile: dict, titles: list[str], sites: list[str], pages: list[str], hours: int) -> None:
    prog, cancel = PROGRESS[key(search_id)], CANCEL[key(search_id)]
    mode = profile.get("work_mode") or "both"
    location = (profile.get("location") or "").strip()
    country = profile.get("country") or "usa"
    distance = int(profile.get("distance") or 25)
    per_site = max(5, min(int(profile.get("results_per_site") or 25), 100))

    tasks = []
    if sites:
        for title in titles:
            if mode in ("onsite", "both") and location:
                tasks.append(("board", title, False))
            if mode in ("remote", "both"):
                tasks.append(("board", title, True))
    for url in pages:
        tasks.append(("company", url, None))
    prog["total"] = len(tasks)

    def run_task(task):
        kind, arg, remote = task
        if cancel.is_set():
            return [], {}, "Skipped (cancelled)"
        boards, company = (demo.search_boards, demo.fetch_company) if demo_mode() else (search_boards, fetch_company)
        if kind == "board":
            jobs, errors = boards(sites, arg, location, distance, country, hours, per_site, remote)
            where = "remote" if remote else location
            return jobs, errors, f"“{arg}” ({where}): {len(jobs)} jobs"
        page = detect(arg)
        try:
            jobs = company(arg, profile, hours)
            return jobs, {}, f"{page['name']} ({page['type'].title()}): {len(jobs)} matching jobs"
        except Exception as e:
            return [], {f"{page['type']}:{page['name']}": f"{type(e).__name__}: {e}"}, f"{page['name']}: failed"

    merged: dict[str, dict] = {}
    all_errors: dict[str, str] = {}
    cutoff = cutoff_date(hours)
    # Job-board searches run one at a time (each already queries its sites in parallel),
    # because LinkedIn and Indeed block bursts of requests. Company pages run alongside.
    board_pool, page_pool = ThreadPoolExecutor(max_workers=1), ThreadPoolExecutor(max_workers=3)
    try:
        pending = {(board_pool if t[0] == "board" else page_pool).submit(run_task, t) for t in tasks}
        while pending and not cancel.is_set():
            # Wake up often so a cancel takes effect within half a second.
            finished, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in finished:
                try:
                    jobs, errors, message = fut.result()
                except Exception as e:  # defensive: never leave the search hanging
                    jobs, errors, message = [], {"search": str(e)}, f"A search step failed: {e}"
                all_errors.update(errors)
                for job in jobs:
                    if job.get("date_posted") and job["date_posted"] < cutoff.isoformat():
                        continue
                    _merge(merged, job)
                prog["done"] += 1
                prog["log"].append(message)
        db.upsert_jobs(search_id, list(merged.values()))
        if cancel.is_set():
            # A step that was already talking to a job site finishes in the background; its results are dropped.
            status = "cancelled"
            n = len(merged)
            prog["log"].append(f"Cancelled. Kept the {n} job{'' if n == 1 else 's'} found before you stopped it.")
        else:
            status = "partial" if all_errors and merged else ("failed" if all_errors and not merged else "done")
            prog["log"].append(f"Finished: {len(merged)} unique jobs.")
        db.finish_search(search_id, status, len(merged), all_errors)
        prog["status"] = status
    except Exception as e:
        db.finish_search(search_id, "failed", 0, {**all_errors, "search": str(e)})
        prog["status"] = "failed"
        prog["log"].append(f"Search failed: {e}")
    finally:
        board_pool.shutdown(wait=False, cancel_futures=True)
        page_pool.shutdown(wait=False, cancel_futures=True)


def cancel_search(search_id: int) -> None:
    """Ask a running search to stop. It keeps the jobs found so far."""
    k = key(search_id)
    if PROGRESS.get(k, {}).get("status") != "running" or k not in CANCEL:
        raise ValueError("This search has already finished.")
    CANCEL[k].set()
    PROGRESS[k]["log"].append("Cancelling…")


def _merge(merged: dict[str, dict], job: dict) -> None:
    existing = merged.get(job["id"])
    if not existing:
        merged[job["id"]] = dict(job)
        return
    sources = set(existing["sources"].split(",")) | set(job["sources"].split(","))
    existing["sources"] = ",".join(sorted(sources))
    if len(job.get("description") or "") > len(existing.get("description") or ""):
        existing["description"] = job["description"]
    for key in ("salary_min", "salary_max", "salary_currency", "salary_text", "date_posted", "url_direct"):
        if not existing.get(key) and job.get(key):
            existing[key] = job[key]


def progress(search_id: int) -> dict:
    if key(search_id) in PROGRESS:
        return PROGRESS[key(search_id)]
    s = db.get_search(search_id)
    if not s:
        return {"status": "unknown", "done": 0, "total": 0, "log": []}
    status = s["status"]
    if status == "running":  # marked running, but this copy of the app isn't running it
        db.finish_search(search_id, "interrupted", s.get("total") or 0, s.get("errors") or {})
        status = "interrupted"
    return {"status": status, "done": 0, "total": 0, "log": []}
