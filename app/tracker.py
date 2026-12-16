"""The application tracker: the stages a job can be in, and the numbers shown above the list."""
from __future__ import annotations

# In the order an application normally moves through them. Any move is allowed, also backwards,
# because people pick the wrong stage or log things late.
STAGES = ("saved", "applied", "interview", "offer", "rejected")

# Stages that mean the company answered.
REPLIED = {"interview", "offer", "rejected"}


def summarize(jobs: list[dict]) -> dict:
    """Counts for tracked jobs. Each job needs "status" and "history" (its logged stage changes).

    "applied" counts every job you applied to, whatever came of it, so a rejected application still
    counts. The reply rate goes by the current stage, so a stage picked by mistake and then
    corrected doesn't count. Whether a rejected application ever reached an interview is
    something only its history knows.
    """
    by_stage = {stage: sum(j["status"] == stage for j in jobs) for stage in STAGES}
    applied = sum(n for stage, n in by_stage.items() if stage != "saved")
    replied = sum(by_stage[stage] for stage in REPLIED)
    interviewed = sum(
        j["status"] in ("interview", "offer")
        or (j["status"] == "rejected" and any(step["to_stage"] == "interview" for step in j["history"]))
        for j in jobs
    )
    return {
        "by_stage": by_stage,
        "applied": applied,
        "replied": replied,
        "interviewed": interviewed,
        "reply_rate": round(100 * replied / applied) if applied else None,
    }
