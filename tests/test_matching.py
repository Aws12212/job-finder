"""How jobs are matched to the profile: titles, must-have words, experience, pay, location."""
import pytest

from app.matching import (
    also_accepted,
    evaluate,
    field_of,
    required_years,
    search_queries,
    term_in_title,
    title_fit,
    title_similarity,
    user_experience_years,
)


def profile(**kw) -> dict:
    base = {"titles": [], "required_terms": [], "skills": [], "location": "Ottawa, ON", "work_mode": "both"}
    base.update(kw)
    return base


def job(title: str, description: str = "", **kw) -> dict:
    return {"title": title, "description": description, "location": "Ottawa, ON", "is_remote": 0, **kw}


# ---------- words in titles ----------

@pytest.mark.parametrize(
    "term, title, expected",
    [
        ("Intern", "Software Developer Intern", True),
        ("Intern", "Developer Internship (Summer)", True),  # "-ship" counts
        ("Intern", "Interns - Web Developers", True),  # plural counts
        ("Intern", "International Developer", False),  # bug fix: not a substring match
        ("IT", "IT Support Engineer", True),
        ("IT", "Cybersecurity Incident Investigator", False),  # bug fix: "it" inside "security"
        ("Intern / Co-op", "Software Developer (Co-op)", True),  # either word
        ("Intern or Co-op", "Software Developer Internship", True),
        ("Intern / Co-op", "International Software Developer", False),
        ("Data Analyst", "Senior Data Analysts", True),
    ],
)
def test_term_in_title(term, title, expected):
    assert term_in_title(term, title) is expected


def test_title_similarity_whole_words_and_abbreviations():
    assert title_similarity("Audit and Quality Associate", ["IT"]) == 0  # "it" inside "Audit" and "Quality"
    assert title_similarity("Sr. Software Dev", ["Software Developer"]) == 1  # "dev" -> developer
    assert title_similarity("Embedded C/C++ SW Developer Co-op", ["Software"]) == 1  # "sw" -> software
    assert title_similarity("Data Scientist", ["Data Analyst"]) == 0.5


# ---------- titles (any of) and must-have words (all of) ----------

def test_both_words_required():
    p = profile(required_terms=["Developer", "Intern"])
    assert title_fit("Software Developer Intern", p) == (1.0, [])
    assert title_fit("Senior Developer", p)[1] == ["Intern"]
    assert evaluate(job("Marketing Intern"), p)["filtered"] == "Title doesn't include “Developer”"


def test_any_title_plus_required_word():
    p = profile(titles=["Developer", "Security"], required_terms=["Intern"])
    assert evaluate(job("Security Analyst Intern"), p)["filtered"] is None
    assert evaluate(job("Developer Intern"), p)["filtered"] is None
    assert evaluate(job("Security Analyst"), p)["filtered"] == "Title doesn't include “Intern”"
    assert evaluate(job("Marketing Intern"), p)["filtered"] == "Title doesn't match what you're looking for"


@pytest.mark.parametrize(
    "titles, required, expected",
    [
        (["Developer", "Security"], ["Intern"], ["Developer Intern", "Security Intern"]),
        ([], ["Developer", "Intern"], ["Developer Intern"]),
        (["Software", "IT"], ["Intern / Co-op"], ["Software Intern", "Software Co-op", "IT Intern", "IT Co-op"]),
        (["Internship Coordinator"], ["Intern"], ["Internship Coordinator"]),  # word already in the title
        (["Data Analyst"], [], ["Data Analyst"]),
        ([], [], []),
    ],
)
def test_search_queries(titles, required, expected):
    assert search_queries(profile(titles=titles, required_terms=required)) == expected


# ---------- other words for the same thing ----------

@pytest.mark.parametrize("title", [
    "Software Developer Intern", "Developer (Co-op)", "Software Coop", "Co - op Developer", "Co\u2011op Developer",
    "Summer Student, IT", "Étudiant(e) en informatique", "E\u0301tudiant en informatique", "Stagiaire en TI",
    "Stage d'été - Développeur", "Développeur / Stage", "Programme de stages, TI", "Développeur en alternance",
])
def test_words_for_student_jobs_count_as_one(title):
    for term in ("Intern", "Intern / Co-op", "Student", "Stage"):
        assert title_fit(title, profile(required_terms=[term]))[1] == [], term


@pytest.mark.parametrize("title", [
    "International Developer", "Internal Auditor", "Student Services Advisor", "Student Success Manager",
    "Students' Union IT Manager", "Conseiller aux étudiants", "Stage Manager", "Early-Stage Investor", "Backstage Technician",
    "Cooperative Housing Manager", "New Graduate Developer", "Junior Developer",
])
def test_words_that_only_look_like_student_jobs_dont_count(title):
    assert title_fit(title, profile(required_terms=["Intern / Co-op"]))[1] == ["Intern / Co-op"]


def test_other_must_have_words_are_still_literal():
    assert title_fit("Software Student", profile(required_terms=["Developer"]))[1] == ["Developer"]


@pytest.mark.parametrize("wanted, title, expected", [
    ("Software", "Full-Stack Developer Intern", "Software"),
    ("Software", "Développeuse", "Software"),
    ("Software", "Firmware Engineer Intern", "Software"),
    ("IT", "Cybersecurity Intern", "IT"),
    ("IT", "Service Desk Analyst", "IT"),
    ("IT", "DevSecOps Intern", "IT"),
    ("Finance / IT", "Network Administrator", "IT"),
    ("Software", "Business Developer", None),
    ("Software", "Land Developer", None),
    ("Software", "Program Coordinator", None),
    ("Software", "Cybersecurity Intern", None),  # that's IT
    ("IT", "Security Guard", None),
    ("IT", "Social Network Coordinator", None),
    ("Software Developer", "Firmware Engineer", None),  # a precise title stays precise
])
def test_a_field_accepts_its_titles(wanted, title, expected):
    assert field_of(title, [wanted]) == expected


def test_a_title_from_the_field_scores_between_a_direct_match_and_a_general_title():
    p = profile(titles=["Software"], required_terms=["Intern / Co-op"])
    result = evaluate(job("Full-Stack Developer (Summer Student)"), p)
    assert (result["filtered"], result["title_match"], result["title_field"]) == (None, 75, "Software")
    assert result["similar_terms"] == ["Intern / Co-op"]
    direct = evaluate(job("Software Intern"), p)
    assert (direct["title_match"], direct["title_field"], direct["similar_terms"]) == (100, None, [])
    skipped = evaluate(job("Full-Stack Developer Intern"), {**p, "exclude_keywords": ["Full-Stack"]})
    assert skipped["filtered"] == "Title contains “Full-Stack”"


def test_the_profile_says_which_other_words_count():
    p = profile(titles=["Software", "Nurse"], required_terms=["Intern / Co-op", "Remote"])
    assert [a["word"] for a in also_accepted(p)] == ["Intern / Co-op", "Software"]
    assert also_accepted(p)[0]["also"] == ["Coop", "Student", "Stage", "Stagiaire"]
    for name, examples in ((a["word"], a["also"]) for a in also_accepted(profile(titles=["Software", "IT"]))):
        assert all(field_of(example, [name]) for example in examples)  # the page only promises what's true


# ---------- experience ----------

def test_experience_in_years_and_months():
    assert user_experience_years({"years_experience": 1, "experience_months": 6}) == 1.5
    assert user_experience_years({"years_experience": None, "experience_months": 9}) == 0.75
    assert user_experience_years({"years_experience": None, "experience_months": None}) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Requires 2+ years of experience with Python.", 2),
        ("3-5 years of relevant experience", 3),
        ("You have 10+ years experience leading teams.", 10),
        ("No experience needed.", None),
    ],
)
def test_required_years(text, expected):
    assert required_years(text) == expected


def test_far_more_experience_is_filtered_and_a_bit_more_is_flagged():
    p = profile(titles=["Developer"], years_experience=1, experience_months=0)
    too_much = evaluate(job("Developer", "You have 10+ years of experience."), p)
    assert too_much["filtered"] == "Asks for 10+ years of experience"
    stretch = evaluate(job("Developer", "3+ years of experience required."), p)
    assert stretch["filtered"] is None
    assert stretch["warnings"] == ["Asks for 3+ years of experience"]


# ---------- skip words, pay, skills ----------

def test_senior_skip_word_also_catches_sr():
    p = profile(titles=["Software Developer"], exclude_keywords=["Senior"])
    assert evaluate(job("Sr. Software Developer - Full-Stack"), p)["filtered"] == "Title contains “Senior”"
    assert evaluate(job("Software Developer"), p)["filtered"] is None


def test_pay_below_minimum_is_filtered_using_yearly_amounts():
    p = profile(titles=["Analyst"], min_salary=25, salary_interval="hourly")  # 25/h = 52,000/yr
    assert evaluate(job("Analyst", salary_max=50000), p)["filtered"] == "Pays below your minimum"
    assert evaluate(job("Analyst", salary_max=60000), p)["salary_ok"] is True
    assert evaluate(job("Analyst"), p)["salary_ok"] is None  # not listed: kept


def test_hide_jobs_without_pay():
    p = profile(titles=["Analyst"], hide_no_salary=True)
    assert evaluate(job("Analyst"), p)["filtered"] == "No salary listed"


def test_skills_raise_the_score():
    p = profile(titles=["Data Analyst"], skills=["SQL", "Python", "Tableau", "C"])
    strong = evaluate(job("Data Analyst", "SQL, Python and Tableau daily."), p)
    weak = evaluate(job("Data Analyst", "Answering phones."), p)
    assert strong["matched_skills"] == ["SQL", "Python", "Tableau"]
    assert strong["score"] > weak["score"]
    assert strong["label"] == "Strong"


def test_missing_description_is_not_a_perfect_match():
    p = profile(titles=["Data Analyst"], skills=["SQL"])
    assert evaluate(job("Data Analyst", ""), p)["score"] < 100


# ---------- general titles: the description gets a second look ----------

def test_count_mentions_only_counts_it_in_capitals():
    from app.matching import count_mentions

    assert count_mentions("Make it happen. It is fun.", ["IT"]) == 0
    assert count_mentions("Our IT team supports IT systems.", ["IT"]) == 2
    assert count_mentions("Software, more software and Softwares.", ["Software"]) == 3


def test_general_title_is_kept_when_the_description_is_about_your_titles():
    p = profile(titles=["Software"], required_terms=["Intern"])
    about_software = "A software internship. You'll write software and test software on real hardware."
    kept = evaluate(job("Engineering Intern", about_software), p)
    assert kept["filtered"] is None
    assert kept["title_from_description"] == 3
    assert kept["title_match"] == 50
    barely = evaluate(job("Engineering Intern", "Some software work."), p)
    assert barely["filtered"] == "Title doesn't match what you're looking for"


def test_description_check_only_looks_at_the_start():
    from app import matching

    p = profile(titles=["Software"])
    late = "x" * matching.DESCRIPTION_CHARS + " software software software"
    assert evaluate(job("Engineering Intern", late), p)["filtered"] == "Title doesn't match what you're looking for"


# ---------- location ----------

def test_remote_search_results_must_really_be_remote():
    p = profile(titles=["Intern"])
    office = job("Intern", "Hybrid, 3 days in office.", location="Toronto, Ontario, Canada", is_remote=1)
    real = job("Intern", "This position is fully remote.", location="Toronto, Ontario, Canada", is_remote=1)
    assert evaluate(office, p)["filtered"] == "Not in your area, and not remote"
    assert evaluate(real, p)["filtered"] is None
    assert evaluate(real, p)["is_remote"] == 1


def test_city_search_results_are_trusted_even_in_suburbs():
    p = profile(titles=["Intern"])
    assert evaluate(job("Intern", location="Kanata, Ontario, Canada"), p)["filtered"] is None


def test_remote_only_hides_office_jobs_in_your_city():
    p = profile(titles=["Intern"], work_mode="remote")
    assert evaluate(job("Intern", location="Ottawa, ON", is_remote=1), p)["filtered"] == "Not remote"
