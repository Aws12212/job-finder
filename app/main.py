"""Web server: serves the interface and the JSON API it talks to."""
from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ai, db, demo, search, tracker
from .config import APP_VERSION, STATIC_DIR, ai_enabled, claude_model, demo_mode, hosted_mode, save_api_key
from .cv_export import build_docx, build_html, safe_filename
from .cv_reader import SUPPORTED, extract_text, heuristic_skills
from .matching import also_accepted, evaluate, search_queries
from .sources.boards import BOARD_SITES, countries
from .sources.company_pages import detect

app = FastAPI(title="Job Finder")
db.init()
db.mark_interrupted_searches()  # searches cut off when the app was last closed
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


# ---------------- meta / settings ----------------

@app.get("/api/meta")
def meta():
    last = db.last_completed_search()
    return {
        # The full list comes from the job-board library, which is slow to load and not on the demo server.
        "countries": demo.COUNTRIES if demo_mode() else countries(),
        "sites": [{"key": k, "label": v[0], "hint": v[1]} for k, v in BOARD_SITES.items()],
        "ai_enabled": ai_enabled(),
        "model": claude_model(),
        "last_search": {"started_at": last["started_at"], "id": last["id"]} if last else None,
        "cv_types": list(SUPPORTED),
        "version": APP_VERSION,
        "demo": demo_mode(),
        "hosted": hosted_mode(),
        "source_url": os.environ.get("JOBFINDER_SOURCE_URL"),
    }


@app.post("/api/shutdown")
def shutdown(payload: dict = Body(...)):
    """Lets a newly started copy close this one (used by `python -m app`). Requires a JSON body,
    so a web page in the browser can't trigger it."""
    if payload.get("confirm") is not True:
        raise HTTPException(400, "Missing confirmation")
    if search.is_running():
        raise HTTPException(409, "A search is running")  # never cut a search off
    print("\n  This copy was closed because Job Finder was started again. You can close this window.\n", flush=True)
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True}


@app.post("/api/apikey")
def set_api_key(payload: dict = Body(...)):
    if demo_mode():
        raise HTTPException(400, "The demo doesn't use API keys. Start Job Finder normally to add one.")
    key = (payload.get("key") or "").strip()
    if not key:
        raise HTTPException(400, "Paste your Claude API key.")
    save_api_key(key)
    return {"ai_enabled": True}


# ---------------- profile & CV ----------------

def _str_list(value) -> list[str]:
    if isinstance(value, str):
        value = value.split("\n")
    seen, out = set(), []
    for v in value or []:
        v = str(v).strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def _num(value, cast=float):
    try:
        return cast(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


@app.get("/api/profile")
def get_profile():
    p = db.get_profile()
    p["company_pages_info"] = [{"url": u, **(detect(u) or {"type": None})} for u in p["company_pages"]]
    p["search_queries"] = search_queries(p)[: search.MAX_TITLES]
    p["also_accepted"] = also_accepted(p)
    return p


@app.put("/api/profile")
def put_profile(payload: dict = Body(...)):
    clean = {}
    for key in ("titles", "required_terms", "skills", "exclude_keywords", "company_pages", "sites"):
        if key in payload:
            clean[key] = _str_list(payload[key])
    for key in ("location", "country", "work_mode", "salary_interval"):
        if key in payload:
            clean[key] = str(payload[key] or "").strip()
    if "distance" in payload:
        clean["distance"] = _num(payload["distance"], int) or 25
    if "results_per_site" in payload:
        clean["results_per_site"] = max(5, min(_num(payload["results_per_site"], int) or 25, 100))
    if "min_salary" in payload:
        clean["min_salary"] = _num(payload["min_salary"])
    if "years_experience" in payload:
        years = _num(payload["years_experience"], int)
        clean["years_experience"] = None if years is None else max(0, min(years, 60))
    if "experience_months" in payload:
        months = _num(payload["experience_months"], int)
        clean["experience_months"] = None if months is None else max(0, min(months, 11))
    if "hide_no_salary" in payload:
        clean["hide_no_salary"] = bool(payload["hide_no_salary"])
    if "cv_text" in payload:
        if hosted_mode():
            raise HTTPException(400, "The online demo keeps its sample CV. Run Job Finder on your own computer to use yours.")
        text = str(payload["cv_text"] or "").strip()
        if text != db.get_profile()["cv_text"]:
            clean["cv_text"] = text
            clean["cv_structured"] = None
    db.save_profile(clean)
    return get_profile()


@app.post("/api/cv")
async def upload_cv(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "That file is over 10 MB.")
    try:
        text = extract_text(file.filename or "cv.txt", data)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(400, f"Couldn't read that file: {e}") from e
    profile = db.get_profile()
    update = {"cv_text": text, "cv_filename": file.filename, "cv_structured": None}
    if not profile["skills"]:
        update["skills"] = heuristic_skills(text)
    db.save_profile(update)
    return get_profile()


@app.post("/api/cv/analyze")
def analyze_cv():
    profile = db.get_profile()
    if not profile["cv_text"]:
        raise HTTPException(400, "Upload your CV first.")
    try:
        s = ai.analyze_cv(profile["cv_text"])
    except ai.AIError as e:
        raise HTTPException(400, str(e)) from e
    update: dict = {"cv_structured": s.cv.model_dump()}
    if not profile["titles"]:
        update["titles"] = s.suggested_titles
    if not profile["skills"] or not profile["cv_structured"]:
        update["skills"] = _str_list(s.key_skills)
    if profile["years_experience"] in (None, ""):
        update["years_experience"] = s.years_experience
    if not profile["location"] and s.location:
        update["location"] = s.location
    db.save_profile(update)
    return {"profile": get_profile(), "suggestion": s.model_dump(exclude={"cv"})}


# ---------------- searching ----------------

@app.post("/api/search")
def start_search(payload: dict = Body(...)):
    try:
        return search.start_search(payload.get("period") or "week")
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/search/{search_id}")
def search_status(search_id: int):
    record = db.get_search(search_id)
    if not record:
        raise HTTPException(404, "Search not found")
    return {"search": record, "progress": search.progress(search_id)}


@app.post("/api/search/{search_id}/cancel")
def cancel_search(search_id: int, payload: dict = Body(...)):
    try:
        search.cancel_search(search_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@app.get("/api/searches")
def searches():
    return db.list_searches()


@app.get("/api/history")
def history():
    return db.history_counts()


@app.post("/api/history/clear")
def clear_history(payload: dict = Body(...)):
    """Start fresh: delete past searches and the jobs found. Profile and CV are kept."""
    if search.is_running():
        raise HTTPException(400, "A search is running. Wait for it to finish, then try again.")
    result = db.clear_history(bool(payload.get("keep_saved", True)), bool(payload.get("keep_tailored", True)))
    search.forget()
    return result


def _job_summary(job: dict, profile: dict, cutoff, since: str | None, tailored: dict) -> dict:
    ev = evaluate(job, profile, cutoff)
    desc = job.pop("description") or ""
    job["snippet"] = desc[:400]
    job["has_description"] = bool(desc.strip())
    job["is_new"] = bool(since and job["first_seen"] >= since)
    job["tailored_id"] = tailored.get(job["id"])
    job.update(ev)
    return job


@app.get("/api/jobs")
def list_jobs(search_id: int | None = None, view: str = "search"):
    profile = db.get_profile()
    tailored = {}
    for t in reversed(db.list_tailored()):
        tailored[t["job_id"]] = t["id"]
    if view == "tracked":
        jobs = [_job_summary(j, profile, None, None, tailored) for j in db.tracked_jobs()]
        return {"search": None, "jobs": jobs, "tracker": tracker.summarize(jobs)}
    record = db.get_search(search_id) if search_id else (db.list_searches(1) or [None])[0]
    if not record:
        return {"search": None, "jobs": []}
    started = datetime.fromisoformat(record["started_at"])
    cutoff = (started - timedelta(hours=record["hours"] or 168)).date()
    jobs = [_job_summary(j, profile, cutoff, record["started_at"], tailored)
            for j in db.jobs_for_search(record["id"])]
    return {"search": record, "jobs": jobs}


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {**job, "history": db.job_history(job_id)}


@app.post("/api/jobs/{job_id}/status")
def job_status(job_id: str, payload: dict = Body(...)):
    """Move a job to a tracker stage, hide it ("hidden"), or clear its status ("")."""
    status = payload.get("status") or ""
    if status not in ("", "hidden", *tracker.STAGES):
        raise HTTPException(400, "Unknown status")
    if not db.set_job_status(job_id, status):
        raise HTTPException(404, "Job not found")
    return {"ok": True, "history": db.job_history(job_id)}


@app.post("/api/claude-prompt")
def claude_prompt(payload: dict = Body(...)):
    """Builds the "Copy for Claude" message: CV + posting(s) + tailoring instructions."""
    ids = [str(i) for i in payload.get("job_ids") or []]
    if not ids:
        raise HTTPException(400, "Pick at least one job.")
    if len(ids) > ai.MAX_PROMPT_JOBS:
        raise HTTPException(400, f"Pick up to {ai.MAX_PROMPT_JOBS} jobs at a time for one Claude message.")
    profile = db.get_profile()
    if not profile["cv_text"]:
        raise HTTPException(400, "Upload your CV in the Profile & CV tab first.")
    jobs = [j for j in (db.get_job(i) for i in ids) if j]
    if not jobs:
        raise HTTPException(404, "Job not found")
    return {"prompt": ai.chat_prompt(profile["cv_text"], jobs)}


# ---------------- CV tailoring ----------------

@app.post("/api/jobs/{job_id}/tailor")
def tailor(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    profile = db.get_profile()
    if not profile["cv_text"]:
        raise HTTPException(400, "Upload your CV in the Profile tab first.")
    try:
        result = ai.tailor_cv(profile["cv_text"], job)
    except ai.AIError as e:
        raise HTTPException(400, str(e)) from e
    data = result.model_dump()
    tid = db.save_tailored(job_id, data)
    return db.get_tailored(tid)


@app.get("/api/tailored")
def tailored_list():
    return db.list_tailored()


@app.get("/api/tailored/{tid}")
def tailored_get(tid: int):
    t = db.get_tailored(tid)
    if not t:
        raise HTTPException(404, "Not found")
    return t


@app.delete("/api/tailored/{tid}")
def tailored_delete(tid: int):
    db.delete_tailored(tid)
    return {"ok": True}


def _filename(t: dict) -> str:
    cv = t["result"]["cv"]
    return safe_filename(cv.get("name") or "CV", t.get("job_company") or "", t.get("job_title") or "")


@app.get("/api/tailored/{tid}/docx")
def tailored_docx(tid: int):
    t = db.get_tailored(tid)
    if not t:
        raise HTTPException(404, "Not found")
    name = _filename(t) + ".docx"
    return Response(
        build_docx(t["result"]["cv"]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@app.get("/api/tailored/{tid}/view", response_class=HTMLResponse)
def tailored_view(tid: int):
    t = db.get_tailored(tid)
    if not t:
        raise HTTPException(404, "Not found")
    return build_html(t["result"]["cv"], _filename(t))
