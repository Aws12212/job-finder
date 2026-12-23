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
    monkeypatch.setattr(second, "FULL_LABELS", tmp_path / "labels-second-full.csv")
    monkeypatch.setattr(second, "FIRST_PASS", tmp_path / "labels-second-first-pass.csv")
    monkeypatch.setattr(second, "FIRST_LABELS", tmp_path / "labels.csv")
    monkeypatch.setattr(second, "EARLIER_LABELS", [second.FIRST_LABELS])
    monkeypatch.setattr(second, "HERE", tmp_path)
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
    assert (info["repeats_removed"], info["in_earlier_evaluations"], info["labelled_sample"]) == (1, 1, 60)
    assert "id101" not in chosen
    assert "id100" in chosen and "id1" not in chosen  # the listing with more text is kept


def test_one_ad_under_two_names_or_places_counts_once():
    text = "You will build our web application. " * 20
    ads = [job(1, company="Junior Athletics", location="", description=text),
           job(2, company="Metanoya Marketing", location="Remote", description=text),
           job(3, title="Data Intern", description=text), job(4, description="Short."), job(5, description="Short.")]
    assert {j["id"] for j in second.once_each(ads)} == {"id1", "id3", "id4", "id5"}


def test_the_third_evaluation_has_its_own_files_and_leaves_out_both_earlier_ones(files):
    second.take_sample([job(n) for n in range(60)], SEARCH, seed=1)
    label.save_label(label.load_jobs()[0], True, "")
    mine = label.load_jobs()[0]
    with second.FULL_LABELS.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, second.COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(j for j in label.load_jobs() if j is not mine)

    second.use("third")
    assert second.read_labels(second.LABELS) == []
    toronto = {**SEARCH, "params": {**SEARCH["params"], "location": "Toronto, ON"}}
    found = [job(n, location="Toronto, ON") for n in range(130)]  # 0 to 59 were in the second, for another city
    found.append(job(200, title="Linux Intern", company="Aptiv", location="Toronto, ON"))  # in the first
    info = second.take_sample(found, toronto, size=200, seed=1)
    assert (info["labelled_sample"], info["in_earlier_evaluations"]) == (70, 61)
    assert not {j["id"] for j in label.load_jobs()} & {f"id{n}" for n in range(60)}
    assert TestClient(label.create()).get("/api/city").json() == {"city": "Toronto"}
    assert len(second.read_labels(files / "labels-second.csv")) == 1  # untouched


def test_the_report_uses_the_city_that_was_searched(files):
    away = {**SEARCH, "params": {**SEARCH["params"], "location": "Toronto, ON"}}
    # Found by the remote search, but an office job: only fine near the searched city.
    office = [{**job(n, location="Toronto, ON", description="In the office."), "is_remote": 1} for n in range(60)]
    second.take_sample(office, away)
    write_full_labels([True] * 60)
    text = evaluate.report_second()
    assert "Recall: 100% (60 of 60)" in text
    assert "Without both of those (the rules before)" in text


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
    assert "60 jobs not used in an earlier evaluation, 45 labelled relevant." in text
    assert "Precision: 75% (45 of 60), 95% interval 63% to 84%" in text
    assert "Recall: 100% (45 of 45), 95% interval 92% to 100%" in text
    assert "WARNING" not in text


def test_changing_the_rules_afterwards_is_pointed_out(page):
    for n in range(60):
        page.post("/api/label", json={"id": f"id{n}", "relevant": True})
    info = json.loads(second.INFO.read_text(encoding="utf-8"))
    second.INFO.write_text(json.dumps({**info, "rules": "different"}), encoding="utf-8")
    assert "WARNING: the matching rules changed" in page.get("/api/results").json()["text"]


def test_a_site_that_refused_requests_is_mentioned(files):
    second.take_sample([job(n) for n in range(60)], {**SEARCH, "errors": {"linkedin": "429"}})
    page = TestClient(label.create())
    for n in range(60):
        page.post("/api/label", json={"id": f"id{n}", "relevant": True})
    assert "Note: linkedin refused some requests" in page.get("/api/results").json()["text"]


# ---------- the full set of labels ----------

def write_full_labels(relevant):
    with second.FULL_LABELS.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, second.COLUMNS)
        writer.writeheader()
        writer.writerows({"id": f"id{n}", "relevant": "1" if yes else "0"} for n, yes in enumerate(relevant))


def test_the_main_labels_come_first_and_win_over_the_full_set(page):
    for n in range(20):  # the main set stops after 20 of the 60: 10 relevant, 10 not
        page.post("/api/label", json={"id": f"id{n}", "relevant": n < 10})
    write_full_labels([n < 5 or n >= 50 for n in range(60)])  # calls 5 to 9 irrelevant, and adds 50 to 59
    alone, combined = evaluate.report_second().split("With the full set's labels for the other 40 jobs")

    assert "20 jobs not used in an earlier evaluation, 10 labelled relevant." in alone
    assert "Precision: 50% (10 of 20)" in alone
    assert "(60 jobs, 20 relevant)" in combined  # the main set's 10, not the full set's 5, plus the full set's 10
    assert "Precision: 33% (20 of 60)" in combined
    assert "agreed on 15 (75%). Cohen's kappa: 0.50" in combined


def test_agreement_is_measured_before_the_recheck(page):
    for n in range(20):
        page.post("/api/label", json={"id": f"id{n}", "relevant": n < 10})
    second.FIRST_PASS.write_bytes(second.LABELS.read_bytes())
    write_full_labels([n < 5 for n in range(60)])
    for n in range(5, 10):  # after a recheck, the main set agrees with the full one everywhere
        page.post("/api/label", json={"id": f"id{n}", "relevant": False})
    text = evaluate.report_second()
    assert "20 jobs not used in an earlier evaluation, 5 labelled relevant." in text
    assert "changed 5 answers" in text
    assert "agreed on 15 (75%)" in text


def test_the_full_set_never_reaches_the_labelling_page(page):
    write_full_labels([True] * 60)
    assert all(j["relevant"] is None for j in page.get("/api/jobs").json())
    assert page.get("/api/results").status_code == 409


def test_a_result_with_only_the_full_set_says_so(page):
    write_full_labels([n < 30 for n in range(60)])
    text = evaluate.report_second()
    assert text.startswith("There's one set of labels for these jobs")
    assert "With the full set's labels for the 60 jobs (60 jobs, 30 relevant)" in text
    assert "kappa" not in text


def test_an_unfinished_full_set_is_refused(page):
    write_full_labels([True] * 59)
    with pytest.raises(SystemExit, match="1 jobs in the snapshot have no label"):
        evaluate.report_second()


@pytest.mark.parametrize(("one", "other", "text"), [
    ({"a": True, "b": False}, {"a": True, "b": False, "c": True}, "agreed on 2 (100%). Cohen's kappa: 1.00"),
    ({"a": True, "b": False}, {"a": False, "b": True}, "agreed on 0 (0%). Cohen's kappa: -1.00"),
    ({"a": False}, {"a": False}, "kappa: undefined"),
    ({"a": True}, {"b": True}, "No job is in both sets."),
])
def test_agreement(one, other, text):
    assert text in evaluate.agreement(one, other)


def test_markdown_marks_are_removed_for_reading():
    assert label.readable("## About\n\nA **co\\-op** role\\.") == "About\n\nA co-op role."
    assert label.readable(None) == ""


# ---------- uncertainty ----------

def test_interval():
    low, high = evaluate.interval(38, 40)
    assert (low, high) == (pytest.approx(0.835, abs=0.001), pytest.approx(0.986, abs=0.001))
    assert evaluate.interval(0, 0) == (0.0, 1.0)
    assert evaluate.interval(10, 10)[1] == 1.0
