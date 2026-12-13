"""Copy the jobs from one search into eval/data/jobs.jsonl, so the evaluation keeps working after
"Start fresh" or new searches.

    python -m eval.snapshot                 # the latest search with results
    python -m eval.snapshot --search-id 10

The snapshot holds third-party job postings, so it stays on your computer (eval/data/ is git-ignored).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = ("id", "title", "company", "location", "sources", "is_remote", "date_posted", "salary_min", "salary_max",
          "salary_currency", "salary_text", "job_type", "description")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--search-id", type=int, help="search to copy (default: the latest one with results)")
    parser.add_argument("--data-dir", default=str(HERE.parent / "data"), help="the app's data folder")
    parser.add_argument("--out", default=str(HERE / "data" / "jobs.jsonl"))
    args = parser.parse_args()

    os.environ["JOBFINDER_DATA_DIR"] = args.data_dir
    sys.path.insert(0, str(HERE.parent))
    from app import db

    searches = db.list_searches(100)
    search = next((s for s in searches if s["id"] == args.search_id), None) if args.search_id else \
        next((s for s in searches if s["total"]), None)
    if not search:
        sys.exit("No search with results found.")
    jobs = db.jobs_for_search(search["id"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for job in sorted(jobs, key=lambda j: j["id"]):
            f.write(json.dumps({k: job.get(k) for k in FIELDS}, ensure_ascii=False) + "\n")
    print(f"Saved {len(jobs)} jobs from search {search['id']} ({search['params'].get('label')}, "
          f"{', '.join(search['params'].get('titles') or [])}) to {out}")


if __name__ == "__main__":
    main()
