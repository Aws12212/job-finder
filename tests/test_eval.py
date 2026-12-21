"""The evaluation code itself, on a tiny made-up dataset (the real snapshot stays on your computer)."""
from app import matching
from eval.evaluate import FIXES, run

PROFILE = {"titles": ["Software"], "required_terms": ["Intern"], "location": "Ottawa, ON", "work_mode": "both"}


def job(title, location="Ottawa, ON", is_remote=0, description=""):
    return {"title": title, "location": location, "is_remote": is_remote, "description": description}


JOBS = {
    "a": job("Software Intern"),
    "b": job("Software Intern", "Toronto, ON", is_remote=1, description="Hybrid, 3 days a week in the office."),
    "c": job("International Software Sales"),
    "d": job("Engineering Intern", description="Write software. Ship software. Test software."),
    "e": job("Marketing Intern"),
}
RELEVANT = {"a": True, "b": False, "c": False, "d": True, "e": False}


def test_precision_and_recall():
    everything = run(JOBS, RELEVANT, None)
    assert (everything["shown"], everything["precision"], everything["recall"]) == (5, 0.4, 1.0)
    result = run(JOBS, RELEVANT, PROFILE)
    assert (result["shown"], result["hits"]) == (2, 2)
    assert result["precision"] == 1.0 and result["recall"] == 1.0


def test_switching_a_fix_off_shows_its_value_and_is_undone_afterwards():
    original = matching.term_in_title
    no_word_boundaries = run(JOBS, RELEVANT, PROFILE, ("whole-word matching",))
    assert no_word_boundaries["wrongly_shown"] == ["c"]  # "Intern" inside "International"
    assert matching.term_in_title is original
    assert run(JOBS, RELEVANT, PROFILE, ("remote check",))["wrongly_shown"] == ["b"]
    assert run(JOBS, RELEVANT, PROFILE, ("description check for general titles",))["missed"] == [
        ("d", "Title doesn't match what you're looking for")]
    jobs = {"s": job("Software Student"), "f": job("Developer Intern")}
    both = {"s": True, "f": True}
    assert run(jobs, both, PROFILE)["missed"] == []
    assert [i for i, _ in run(jobs, both, PROFILE, ("other words for student jobs",))["missed"]] == ["s"]
    assert [i for i, _ in run(jobs, both, PROFILE, ("titles from the same field",))["missed"]] == ["f"]
    assert set(FIXES) >= {"remote check", "whole-word matching", "description check for general titles"}
