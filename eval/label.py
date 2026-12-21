"""Label jobs for the second or third evaluation, one at a time, in the browser.

    python -m eval.label        (on Windows: double-click "Label jobs.bat")
    python -m eval.label --third

The first time, it takes a random sample of new jobs from your latest search. It never shows what the app
thinks of a job: knowing that would pull your answers towards it. Every answer is saved at once, so you can
stop and carry on later. The results appear when every job has an answer.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import second
from .snapshot import FIELDS

PAGE = Path(__file__).with_name("label.html")
PORT = 8767
_lock = threading.Lock()


def load_jobs() -> list[dict]:
    with second.JOBS.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def save_label(job: dict, relevant: bool, reason: str) -> None:
    with _lock:
        rows = {row["id"]: row for row in second.read_labels(second.LABELS)}
        rows[job["id"]] = {"id": job["id"], "relevant": "1" if relevant else "0", "title": job["title"],
                           "company": job.get("company"), "location": job.get("location"), "reason": reason}
        # Written next to the file and then swapped in, so a crash can't leave half a file behind.
        temporary = second.LABELS.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, second.COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows.values())
        os.replace(temporary, second.LABELS)


def readable(description: str | None) -> str:
    """Postings are Markdown. Drop the marks that get in the way of reading."""
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!&<>|~])", r"\1", description or "")
    return re.sub(r"\*\*|^#+ ", "", text, flags=re.M).strip()


def create() -> FastAPI:
    app = FastAPI(title="Label jobs", docs_url=None, redoc_url=None)
    jobs = {job["id"]: job for job in load_jobs()}

    def labels() -> dict[str, dict]:
        return {row["id"]: row for row in second.read_labels(second.LABELS) if row["id"] in jobs}

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.get("/api/city")
    def city():
        return {"city": second.city()}

    @app.get("/api/jobs")
    def list_jobs():
        done = labels()
        return [{
            "id": job["id"], "title": job["title"], "company": job.get("company"), "location": job.get("location"),
            "job_type": job.get("job_type"), "description": readable(job.get("description")),
            "relevant": done[job["id"]]["relevant"] == "1" if job["id"] in done else None,
            "reason": done[job["id"]]["reason"] if job["id"] in done else "",
        } for job in jobs.values()]

    @app.post("/api/label")
    def label(payload: dict = Body(...)):
        job = jobs.get(str(payload.get("id")))
        if not job:
            raise HTTPException(404, "Unknown job")
        if not isinstance(payload.get("relevant"), bool):
            raise HTTPException(400, "relevant must be true or false")
        save_label(job, payload["relevant"], " ".join(str(payload.get("reason") or "").split())[:300])
        return {"ok": True}

    @app.get("/api/results")
    def results():
        left = len(jobs) - len(labels())
        if left:  # seeing them early could change how the rest are labelled
            raise HTTPException(409, f"{left} jobs still need an answer.")
        from . import evaluate

        return {"text": evaluate.report_second()}

    return app


def sample_latest_search(data_dir: str) -> None:
    os.environ["JOBFINDER_DATA_DIR"] = data_dir
    from app import db

    search = next((s for s in db.list_searches(100) if s["total"]), None)
    if not search:
        raise ValueError("There's no search with results yet. Open Job Finder, run a search over the last month, then try again.")
    jobs = [{k: job.get(k) for k in FIELDS} for job in db.jobs_for_search(search["id"])]
    info = second.take_sample(jobs, search)
    print(f"  Chose {info['labelled_sample']} of {info['found']} jobs at random. Left out: "
          f"{info['repeats_removed']} repeated ads and {info['in_earlier_evaluations']} jobs you labelled before.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", default=str(second.HERE.parent / "data"), help="the app's data folder")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--third", action="store_true", help="label the third evaluation's jobs")
    args = parser.parse_args()
    if args.third:
        second.use("third")
    if not second.JOBS.exists():
        try:
            sample_latest_search(args.data_dir)
        except ValueError as e:
            sys.exit(f"\n  {e}\n")
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  Label your jobs at {url}\n  Every answer is saved. Close this window when you want to stop.\n")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
