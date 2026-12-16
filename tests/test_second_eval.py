"""The second evaluation: a fair sample, blind labelling, and results that say how sure they are."""
import csv
import json

import pytest
from fastapi.testclient import TestClient

from eval import evaluate, label, second


def job(n, title="Software Intern", company=None, location="Ottawa, ON", description="Write software."):
    return {"id": f"id{n}", "title": title, "company": company or f"Company {n}", "location": location,
            "is_remote": 0, "description": description, "job_type": "internship"}


SEARCH = {"started_at": "2026-12-15T10:00:00+00:00", "params": {"titles": ["Software Intern"], "label": "last month"}}


@pytest.fixture
def files(tmp_path, monkeypatch):
    """An evaluation folder of its own, where the first evaluation labelled one job."""
    monkeypatch.setattr(second, "JOBS", tmp_path / "data" / "second.jsonl")
    monkeypatch.setattr(second, "INFO", tmp_path / "second.json")
    monkeypatch.setattr(second, "LABELS", tmp_path / "labels-second.csv")
    monkeypatch.setattr(second, "FIRST_LABELS", tmp_path / "labels.csv")
    with second.FIRST_LABELS.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, second.COLUMNS)
        writer.writeheader()
        writer.writerow({"id": "old", "relevant": "1", "title": "Linux Intern", "company": "Aptiv",
                         "location": "Ottawa, ON, Canada", "reason": ""})
    return tmp_path


# ---------- choosing the jobs ----------

@pytest.mark.parametrize(("a", "b", "same"), [
    (("Cloud Intern", "Aptiv", "Ottawa, ON"), ("Cloud Intern", "Aptiv plc", "Ottawa, Canada"), True),
    (("IT Intern", "Kinaxis Inc.", "Ottawa"), ("IT intern", "Kinaxis", "Ottawa, ON"), True),
    (("IT Intern", "Kinaxis", "Ottawa"), ("IT Intern", "Kinaxis", "Toronto"), False),
    (("IT Intern", "Ciena", "Ottawa"), ("IT Intern", "Kinaxis", "Ottawa"), False),
    (("IT Intern", "Canada Inc", "Ottawa"), ("IT Intern", "Corp Limited", "Ottawa"), False),  # only suffixes
])
def test_the_same_ad_under_two_company_names(a, b, same):
    one, other = ({"title": t, "company": c, "location": place} for t, c, place in (a, b))
    assert (second.same_ad(one) == second.same_ad(other)) is same


def test_the_sample_leaves_out_repeats_and_jobs_already_labelled(files):
    found = [job(n) for n in range(60)]
    found.append(job(100, company="Company 1 Inc", description="Write software. A longer text to judge by."))
    found.append(job(101, title="Linux Intern", company="Aptiv plc", location="Ottawa, Canada"))
    info = second.take_sample(found, SEARCH, size=200, seed=1)

    chosen = {j["id"] for j in label.load_jobs()}
    assert (info["repeats_removed"], info["in_first_evaluation"], info["labelled_sample"]) == (1, 1, 60)
    assert "id101" not in chosen
    assert "id100" in chosen and "id1" not in chosen  # the listing with more text is kept


def test_the_sample_is_random_but_repeatable(files):
    found = [job(n) for n in range(300)]
    samples = []
    for seed in (1, 1, 2):
        second.take_sample(found, SEARCH, size=100, seed=seed)
        samples.append([j["id"] for j in label.load_jobs()])
    assert samples[0] == samples[1] != samples[2]
    assert len(samples[0]) == 100
    assert samples[0] != sorted(samples[0])


def test_a_search_with_hardly_anything_new_is_refused(files):
    with pytest.raises(ValueError, match="Only 10 of the 10 jobs"):
        second.take_sample([job(n) for n in range(10)], SEARCH)
    assert not second.JOBS.exists()


def test_existing_labels_are_never_thrown_away(files):
    second.take_sample([job(n) for n in range(60)], SEARCH)
    label.save_label(label.load_jobs()[0], True, "")
    with pytest.raises(ValueError, match="already has labels"):
        second.take_sample([job(n) for n in range(60)], SEARCH)


# ---------- labelling ----------

@pytest.fixture
def page(files):
    second.take_sample([job(n) for n in range(60)], SEARCH, seed=1)
    return TestClient(label.create())


def test_the_page_is_blind(page):
    """Nothing about the app's own opinion may reach the person labelling."""
    assert set(page.get("/api/jobs").json()[0]) == {
        "id", "title", "company", "location", "job_type", "description", "relevant", "reason"}
    assert page.get("/api/results").status_code == 409  # nor the results, before the last answer


def test_answers_are_saved_and_can_be_changed(page):
    page.post("/api/label", json={"id": "id3", "relevant": True, "reason": "close, but  \n software"})
    page.post("/api/label", json={"id": "id4", "relevant": False})
    page.post("/api/label", json={"id": "id3", "relevant": False, "reason": 'says "hardware", mostly'})

    later = {j["id"]: j for j in TestClient(label.create()).get("/api/jobs").json()}  # after a restart
    assert (later["id3"]["relevant"], later["id3"]["reason"]) == (False, 'says "hardware", mostly')
    assert later["id4"]["relevant"] is False and later["id5"]["relevant"] is None
    assert len(second.read_labels(second.LABELS)) == 2


@pytest.mark.parametrize(("body", "status"), [
    ({"id": "nope", "relevant": True}, 404), ({"id": "id1"}, 400), ({"id": "id1", "relevant": "yes"}, 400)])
def test_bad_answers_are_refused(page, body, status):
    assert page.post("/api/label", json=body).status_code == status
    assert second.read_labels(second.LABELS) == []


def test_results_appear_after_the_last_answer(page):
    for n in range(60):
        page.post("/api/label", json={"id": f"id{n}", "relevant": n < 45})
    text = page.get("/api/results").json()["text"]
    assert "60 jobs not used in the first evaluation, 45 labelled relevant." in text
    assert "Precision: 75% (45 of 60), 95% interval 63% to 84%" in text
    assert "Recall: 100% (45 of 45), 95% interval 92% to 100%" in text
    assert "WARNING" not in text


def test_changing_the_rules_afterwards_is_pointed_out(page):
    for n in range(60):
        page.post("/api/label", json={"id": f"id{n}", "relevant": True})
    info = json.loads(second.INFO.read_text(encoding="utf-8"))
    second.INFO.write_text(json.dumps({**info, "rules": "different"}), encoding="utf-8")
    assert "WARNING: the matching rules changed" in page.get("/api/results").json()["text"]


def test_markdown_marks_are_removed_for_reading():
    assert label.readable("## About\n\nA **co\\-op** role\\.") == "About\n\nA co-op role."
    assert label.readable(None) == ""


# ---------- uncertainty ----------

def test_interval():
    low, high = evaluate.interval(38, 40)
    assert (low, high) == (pytest.approx(0.835, abs=0.001), pytest.approx(0.986, abs=0.001))
    assert evaluate.interval(0, 0) == (0.0, 1.0)
    assert evaluate.interval(10, 10)[1] == 1.0
