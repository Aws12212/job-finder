"""The second evaluation: jobs the matching rules have never been measured on.

Some rules were tuned on the first 257 labelled jobs, so those can't show how well the rules do on new
ones. This takes a fresh sample that can:
  - jobs from the first evaluation are left out;
  - an ad that appears twice under slightly different company names counts once;
  - the sample is random, so it isn't picked to look good;
  - the rules' fingerprint is stored, and the evaluation warns if they were changed afterwards.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
JOBS = HERE / "data" / "second.jsonl"  # third-party text: stays out of git
INFO = HERE / "second.json"
LABELS = HERE / "labels-second.csv"  # made by a person
FIRST_PASS = HERE / "labels-second-first-pass.csv"  # the person's answers before rechecking some of them
AI_LABELS = HERE / "labels-second-ai.csv"  # made by an AI assistant, kept apart from the person's
FIRST_LABELS = HERE / "labels.csv"
RULES = (HERE.parent / "app" / "matching.py", HERE.parent / "app" / "sources" / "common.py")

SAMPLE = 200
TOO_FEW = 50
COLUMNS = ["id", "relevant", "title", "company", "location", "reason"]
# What a company adds to its name on one site and not on another.
_SUFFIX = re.compile(r"\b(incorporated|inc|corporation|corp|limited|ltd|llc|plc|canada)\b")


def _norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def same_ad(job: dict) -> tuple[str, str, str]:
    """Equal for two listings of one job, also when the company is "Aptiv" on one and "Aptiv plc" on the other."""
    company = _norm(job.get("company"))
    short = " ".join(_SUFFIX.sub(" ", company).split())
    return _norm(job.get("title")), short or company, _norm((job.get("location") or "").split(",")[0])


def once_each(jobs: list[dict]) -> list[dict]:
    """One listing per job: the one with the most text to judge it by."""
    best: dict[tuple, dict] = {}
    for job in jobs:
        key = same_ad(job)
        if key not in best or len(job.get("description") or "") > len(best[key].get("description") or ""):
            best[key] = job
    return list(best.values())


def rules_fingerprint() -> str:
    text = "".join(path.read_text(encoding="utf-8") for path in RULES)  # newlines are normalised on reading
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_labels(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def take_sample(found: list[dict], search: dict, size: int = SAMPLE, seed: int | None = None) -> dict:
    """Choose the jobs to label from a search's results and store them. Returns the stored description."""
    if read_labels(LABELS):
        raise ValueError(f"{LABELS.name} already has labels. Move it away first if you really want to start over.")
    known = {same_ad(row) for row in read_labels(FIRST_LABELS)}
    distinct = once_each(found)
    fresh = sorted((j for j in distinct if same_ad(j) not in known), key=lambda j: j["id"])
    if len(fresh) < TOO_FEW:
        raise ValueError(f"Only {len(fresh)} of the {len(found)} jobs in this search are new since the first evaluation. "
                         f"Run a search that finds at least {TOO_FEW} new ones, for example over the last month.")
    seed = random.randrange(10**6) if seed is None else seed
    chosen = random.Random(seed).sample(fresh, min(size, len(fresh)))  # also in random order
    info = {
        "taken_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "search": {"started_at": search.get("started_at"), "titles": (search.get("params") or {}).get("titles"),
                   "period": (search.get("params") or {}).get("label"),
                   "location": (search.get("params") or {}).get("location"),
                   # Sites that refused some requests, so they are under-represented here.
                   "incomplete": sorted(search.get("errors") or {})},
        "found": len(found), "repeats_removed": len(found) - len(distinct),
        "in_first_evaluation": len(distinct) - len(fresh), "labelled_sample": len(chosen), "seed": seed,
        "rules": rules_fingerprint(),
    }
    JOBS.parent.mkdir(parents=True, exist_ok=True)
    JOBS.write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in chosen), encoding="utf-8")
    INFO.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return info
