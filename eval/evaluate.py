"""How well do Job Finder's filters pick out the jobs worth looking at?

Runs the app's real matching code over a snapshot of a real search (eval/data/jobs.jsonl, see
eval/snapshot.py) and compares what it shows with hand-made labels (eval/labels.csv).

    python -m eval.evaluate              # tables in the terminal
    python -m eval.evaluate --markdown   # tables for the README
    python -m eval.evaluate --second     # the second evaluation, on jobs the rules weren't tuned on
    python -m eval.evaluate --third      # the third, after the rules were improved

Precision: of the jobs shown, how many are relevant. Recall: of the relevant jobs, how many are shown.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app import matching  # noqa: E402
from eval import second  # noqa: E402


def load(snapshot: Path, labels: Path, profile: Path):
    if not snapshot.exists():
        sys.exit(f"No snapshot at {snapshot}. Create one with: python -m eval.snapshot")
    jobs = {j["id"]: j for j in (json.loads(line) for line in snapshot.open(encoding="utf-8"))}
    with labels.open(encoding="utf-8") as f:
        relevant = {row["id"]: row["relevant"] == "1" for row in csv.DictReader(f)}
    missing = set(jobs) - set(relevant)
    if missing:
        sys.exit(f"{len(missing)} jobs in the snapshot have no label (e.g. {next(iter(missing))}).")
    return jobs, relevant, json.loads(profile.read_text(encoding="utf-8"))


def _substring_match(term: str, job_title: str) -> bool:
    """The original word matching: plain substrings, so "Intern" matched "International"."""
    title = (job_title or "").lower()
    return any(alt.lower() in title for alt in matching.alternatives(term))


# Titles the first evaluation recommended adding, chosen before the second one's jobs were found.
MORE_TITLES = ["Developer", "Firmware", "Linux", "Security"]

# Each fix, and how to switch it off again for comparison.
FIXES = {
    "remote check": lambda: [mock.patch.object(matching, "looks_remote", lambda *a: True)],
    "whole-word matching": lambda: [mock.patch.object(matching, "term_in_title", _substring_match)],
    "experience filter": lambda: [mock.patch.object(matching, "EXPERIENCE_SLACK", 999)],
    "Sr./SW abbreviations": lambda: [mock.patch.object(
        matching, "ABBREVIATIONS", {k: v for k, v in matching.ABBREVIATIONS.items() if k not in ("sr", "sw", "jr")})],
    "other words for student jobs": lambda: [mock.patch.object(matching, "STUDENT_TERMS", frozenset())],
    "titles from the same field": lambda: [mock.patch.object(matching, "FIELDS", {})],
    "description check for general titles": lambda: [mock.patch.object(matching, "DESCRIPTION_MENTIONS", 10**9)],
}


ADDED_AFTER_SECOND = ("other words for student jobs", "titles from the same field")


def run(jobs: dict, relevant: dict, profile: dict | None, without: tuple[str, ...] = ()) -> dict:
    """Score every job; profile=None means "show everything the sites returned"."""
    with ExitStack() as stack:
        for fix in without:
            for patch in FIXES[fix]():
                stack.enter_context(patch)
        shown, wrongly_hidden, missed = [], Counter(), []
        for job_id, job in jobs.items():
            ev = matching.evaluate(job, profile) if profile else {"filtered": None, "score": 0}
            if not ev["filtered"]:
                shown.append((ev["score"], job_id))
            elif relevant[job_id]:
                wrongly_hidden[ev["filtered"].split("“")[0].strip()] += 1
                missed.append((job_id, ev["filtered"]))
    hits = sum(relevant[i] for _, i in shown)
    total_relevant = sum(relevant.values())
    top10 = [i for _, i in sorted(shown, key=lambda s: -s[0])[:10]]
    precision = hits / len(shown) if shown else 0.0
    recall = hits / total_relevant if total_relevant else 0.0
    return {
        "shown": len(shown), "hits": hits, "precision": precision, "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "top10": sum(relevant[i] for i in top10) / len(top10) if top10 else 0.0,
        "missed_because": wrongly_hidden,
        "missed": missed,
        "wrongly_shown": [i for _, i in shown if not relevant[i]],
    }


def interval(hits: int, total: int) -> tuple[float, float]:
    """95% Wilson score interval: the range the true share plausibly lies in, given a sample this small."""
    if not total:
        return 0.0, 1.0
    z, p = 1.96, hits / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, middle - half), min(1.0, middle + half)


def uncertainty(result: dict, total_relevant: int) -> str:
    lines = []
    for name, total in (("Precision", result["shown"]), ("Recall", total_relevant)):
        low, high = interval(result["hits"], total)
        share = f"{result['hits'] / total:.0%}" if total else "-"
        lines.append(f"{name}: {share} ({result['hits']} of {total}), 95% interval {low:.0%} to {high:.0%}")
    return "\n".join(lines)


def agreement(one: dict, other: dict) -> str:
    """How often two people (or a person and an AI) gave the same job the same label."""
    shared = one.keys() & other.keys()
    if not shared:
        return "No job was labelled by both."
    same = sum(one[i] == other[i] for i in shared)
    share = [sum(labels[i] for i in shared) / len(shared) for labels in (one, other)]
    by_chance = share[0] * share[1] + (1 - share[0]) * (1 - share[1])
    # Cohen's kappa: mostly irrelevant jobs would make even two careless labellers agree often.
    kappa = f"{(same / len(shared) - by_chance) / (1 - by_chance):.2f}" if by_chance < 1 else "undefined"
    return (f"Both labelled {len(shared)} jobs and agreed on {same} ({same / len(shared):.0%}). Cohen's kappa: {kappa} "
            "(0 is no better than chance, 1 is full agreement).")


def second_results(jobs: dict, relevant: dict, profile: dict, markdown: bool) -> str:
    coop = {**profile, "required_terms": ["Intern / Co-op"]}
    result = run(jobs, relevant, coop)
    broader = {**coop, "titles": [*profile["titles"], *MORE_TITLES]}
    rows = [("Everything the sites returned", run(jobs, relevant, None)), ("Job Finder (Intern / Co-op)", result),
            ("... plus titles " + ", ".join(MORE_TITLES), run(jobs, relevant, broader))]
    rows += [(f"Without the {fix}", run(jobs, relevant, coop, (fix,))) for fix in FIXES]
    # What the second evaluation measured: the rules before it led to changes.
    rows.append(("Without both of those (the rules before)", run(jobs, relevant, coop, ADDED_AFTER_SECOND)))
    return table(rows, markdown) + "\n\n" + uncertainty(result, sum(relevant.values()))


def report_second(markdown: bool = False) -> str:
    """The second evaluation, with the settings the first one ended up recommending.

    The person's labels are the result. If an AI labelled the jobs too, a second result adds its labels for the
    jobs the person didn't get to, along with how often the two agreed.
    """
    if not second.AI_LABELS.exists():
        jobs, relevant, profile = load(second.JOBS, second.LABELS, HERE / "profile.json")
        by_ai = {}
    else:
        jobs, by_ai, profile = load(second.JOBS, second.AI_LABELS, HERE / "profile.json")
        relevant = {row["id"]: row["relevant"] == "1" for row in second.read_labels(second.LABELS) if row["id"] in jobs}
    info = json.loads(second.INFO.read_text(encoding="utf-8"))
    profile = {**profile, "location": info["search"].get("location") or profile["location"]}
    by_person = {i: job for i, job in jobs.items() if i in relevant}
    parts = [f"{len(by_person)} jobs not used in an earlier evaluation, {sum(relevant.values())} labelled relevant."
             if by_person else "No person has labelled these jobs yet, so this rests on an AI's labels alone."]
    if info["search"].get("incomplete"):
        parts.append(f"Note: {', '.join(info['search']['incomplete'])} refused some requests during this search, "
                     "so there are fewer jobs from there than usual.")
    if info["rules"] != second.rules_fingerprint():
        parts.append("WARNING: the matching rules changed after these jobs were chosen. If that was because of these\n"
                     "jobs, this no longer shows how the rules do on jobs they haven't seen.")
    if by_person:
        parts.append(second_results(by_person, relevant, profile, markdown))
    if by_ai:
        combined = {**by_ai, **relevant}
        # Rechecking the jobs they disagreed on brings them closer, so agreement is measured on the first answers.
        before = {row["id"]: row["relevant"] == "1" for row in second.read_labels(second.FIRST_PASS)}
        changed = sum(relevant.get(i) != label for i, label in before.items())
        parts.append(f"With an AI's labels for the {'other ' if by_person else ''}{len(jobs) - len(by_person)} jobs "
                     f"({len(jobs)} jobs, {sum(combined.values())} relevant)")
        if by_person:
            parts.append(agreement(before or relevant, by_ai))
        parts.append(second_results(jobs, combined, profile, markdown))
        if before:
            parts.insert(1, f"The person rechecked the jobs where an AI disagreed, and changed {changed} answers.")
    return "\n\n".join(parts)


def table(rows: list[tuple[str, dict]], markdown: bool) -> str:
    head = ["", "Jobs shown", "Relevant shown", "Precision", "Recall", "F1", "Top 10 precision"]
    lines = []
    for name, r in rows:
        lines.append([name, str(r["shown"]), str(r["hits"]), f"{r['precision']:.0%}", f"{r['recall']:.0%}",
                      f"{r['f1']:.2f}", f"{r['top10']:.0%}"])
    if markdown:
        out = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] + ["---:"] * (len(head) - 1)) + "|"]
        out += ["| " + " | ".join(line) + " |" for line in lines]
        return "\n".join(out)
    widths = [max(len(x) for x in col) for col in zip(head, *lines, strict=True)]

    def fmt(cells):
        return "  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(cells, widths, strict=True)))

    return "\n".join([fmt(head), "  ".join("-" * w for w in widths)] + [fmt(line) for line in lines])


def relevant_in(jobs: dict, relevant: dict) -> dict:
    return {job_id: relevant[job_id] for job_id in jobs}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshot", type=Path, default=HERE / "data" / "jobs.jsonl")
    parser.add_argument("--labels", type=Path, default=HERE / "labels.csv")
    parser.add_argument("--profile", type=Path, default=HERE / "profile.json")
    parser.add_argument("--markdown", action="store_true", help="print Markdown tables")
    parser.add_argument("--details", action="store_true", help="list the jobs it gets wrong")
    parser.add_argument("--second", action="store_true", help="the second evaluation (labelled with eval.label)")
    parser.add_argument("--third", action="store_true", help="the third evaluation (labelled with eval.label --third)")
    args = parser.parse_args()
    if args.second or args.third:
        second.use("third" if args.third else "second")
        print(report_second(args.markdown))
        return

    jobs, relevant, profile = load(args.snapshot, args.labels, args.profile)
    coop = {**profile, "required_terms": ["Intern / Co-op"]}
    broader = {**coop, "titles": [*profile["titles"], *MORE_TITLES]}
    print(f"{len(jobs)} jobs, {sum(relevant.values())} labelled relevant.\n")

    settings = [
        ("Everything the sites returned", run(jobs, relevant, None)),
        ("Job Finder, must-have word: Intern", run(jobs, relevant, profile)),
        ("Job Finder, must-have word: Intern / Co-op", run(jobs, relevant, coop)),
        ("... plus titles Developer, Firmware, Linux, Security", run(jobs, relevant, broader)),
    ]
    print("Settings\n" + table(settings, args.markdown) + "\n")

    best = settings[2][1]
    print("How sure that is (Intern / Co-op)\n" + uncertainty(best, sum(relevant.values())) + "\n")
    # Some ads were found twice, once as "Aptiv" and once as "Aptiv plc".
    once = {j["id"]: j for j in second.once_each(list(jobs.values()))}
    print(f"Counting repeated ads once ({len(once)} jobs, {sum(relevant[i] for i in once)} relevant)\n"
          + table([("Everything the sites returned", run(once, relevant_in(once, relevant), None)),
                   ("Job Finder, must-have word: Intern / Co-op", run(once, relevant_in(once, relevant), coop))],
                  args.markdown) + "\n")

    ablations = [("All fixes (Intern / Co-op)", best)]
    ablations += [(f"Without the {fix}", run(jobs, relevant, coop, (fix,))) for fix in FIXES]
    ablations.append(("Without any of these fixes", run(jobs, relevant, coop, tuple(FIXES))))
    print("What each fix is worth\n" + table(ablations, args.markdown) + "\n")

    if best["missed_because"]:
        print("Relevant jobs still hidden, and why:")
        for reason, n in best["missed_because"].most_common():
            print(f"  {n:3}  {reason}")
    if args.details:
        print("\nHidden but relevant:")
        for job_id, reason in sorted(best["missed"], key=lambda m: jobs[m[0]]["title"]):
            print(f"  {jobs[job_id]['title'][:70]:70}  {reason}")
        print("\nShown but not relevant:")
        for job_id in best["wrongly_shown"]:
            print(f"  {jobs[job_id]['title'][:70]:70}  {jobs[job_id]['location']}")


if __name__ == "__main__":
    main()
