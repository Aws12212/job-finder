"""Demo mode (`python -m app --demo`): a fictional candidate and made-up jobs, so anyone can try the app
in seconds. Searches return sample results without going online, and AI features are off."""
from __future__ import annotations

import random
import time
from datetime import date, datetime, timedelta, timezone

from . import db
from .sources.common import make_job_id

# Seconds each fake search step takes, so the progress bar is visible. Tests set this to (0, 0).
DELAY = (0.3, 0.8)

CV = """Jordan Rivera
Ottawa, ON | jordan.rivera@example.com | github.com/jordan-rivera-demo

SKILLS
Python, Java, SQL, JavaScript, React, Git, Linux, Docker, REST APIs, Networking

EXPERIENCE
IT Help Desk Assistant, Carleton Student Tech Centre, Ottawa, ON (Sep 2025 - Present)
- Resolved 40+ hardware, network and account tickets a week for students and staff
- Wrote a Python script that automated laptop loan tracking, saving 5 hours a week

PROJECTS
- Campus Eats: a React + Flask app for ordering from campus cafes (300 weekly users)
- Homelab: Docker, Linux and a self-hosted Git server on a Raspberry Pi

EDUCATION
BSc Computer Science (Co-op), Carleton University, Ottawa (expected 2028)
"""

PROFILE = {
    "cv_text": CV, "cv_filename": "Jordan_Rivera_CV.pdf (sample)",
    "titles": ["Software", "IT"], "required_terms": ["Intern / Co-op"],
    "skills": ["Python", "Java", "SQL", "JavaScript", "React", "Git", "Linux", "Docker", "REST APIs", "Networking"],
    "years_experience": 0, "experience_months": 10, "location": "Ottawa, ON", "country": "canada",
    "distance": 25, "work_mode": "both", "min_salary": 20, "salary_interval": "hourly",
    "exclude_keywords": ["Senior"], "sites": ["indeed", "linkedin", "glassdoor"],
    "company_pages": ["https://maplebyte.wd3.myworkdayjobs.com/Careers"], "results_per_site": 25,
}


COUNTRIES = [{"value": v, "label": label} for v, label in (
    ("australia", "Australia"), ("canada", "Canada"), ("france", "France"), ("germany", "Germany"),
    ("india", "India"), ("ireland", "Ireland"), ("uk", "United Kingdom"), ("usa", "United States"))]


def _desc(intro: str, does: list[str], wants: list[str], extra: str = "") -> str:
    return (f"## About the role\n\n{intro}\n\n## What you'll do\n\n" + "\n".join(f"- {d}" for d in does)
            + "\n\n## What you bring\n\n" + "\n".join(f"- {w}" for w in wants) + (f"\n\n{extra}" if extra else ""))


# title, company, location, sources, days ago, hourly pay range, description
JOBS = [
    ("Software Developer Co-op (Winter 2027)", "Maple Byte Systems", "Ottawa, Ontario, Canada", "linkedin,indeed", 0, 26, 30,
     _desc("Join our platform team for an 8-month co-op building the services behind our fleet-tracking product.",
           ["Build REST APIs in Python and Java", "Write SQL and tune queries on PostgreSQL",
            "Ship features with Git, Docker and CI"],
           ["Enrolled in a Computer Science or Software Engineering co-op program", "Experience with Python or Java",
            "Familiar with Linux and Git"], "**Location:** Ottawa (hybrid, 2 days in office)")),
    ("IT Support Intern", "Rideau Credit Union", "Ottawa, ON, Canada", "indeed", 1, 22, 24,
     _desc("Help 400 staff stay productive as part of our IT service desk.",
           ["Troubleshoot laptops, accounts and networking issues", "Image and deploy Windows and Linux machines",
            "Document fixes in our knowledge base"],
           ["Studying IT, computer science or similar", "Customer-service mindset", "Some networking knowledge"])),
    ("Software Engineering Intern - Platform", "Northwind Analytics", "Remote, Canada", "linkedin", 0, 28, 32,
     _desc("This is a fully remote position open to students anywhere in Canada.",
           ["Improve our React dashboard", "Build data pipelines in Python and SQL", "Review code with senior engineers"],
           ["Python and JavaScript", "Comfortable with Git", "Curious about data"])),
    ("Junior Developer Co-op", "Gatineau Hydro Tech", "Gatineau, Quebec, Canada", "glassdoor,indeed", 2, None, None,
     _desc("A 4-month co-op on our internal software tools team (bilingual workplace).",
           ["Maintain internal web software in JavaScript and React", "Automate reports with Python",
            "Fix bugs reported by software users"],
           ["JavaScript or Python", "French is an asset"])),
    ("Cloud & IT Infrastructure Co-op", "Kanata Networks", "Kanata, Ontario, Canada", "linkedin", 3, 24, 27,
     _desc("Work alongside our infrastructure team on cloud migrations.",
           ["Automate server setup with Docker and scripts", "Monitor Linux systems", "Help with networking changes"],
           ["Linux and networking basics", "Scripting in Python or Bash",
            "1+ years of experience in a technical role is an asset"])),
    ("Software QA Intern", "Bytown Games", "Ottawa, ON, Canada", "indeed", 4, 21, 21,
     _desc("Test our mobile games before millions of players do.",
           ["Write automated tests in Python", "Report and track bugs", "Work with developers in sprints"],
           ["Attention to detail", "Some Python or Java"])),
    ("Security Analyst Intern", "Shield Federal Solutions", "Ottawa, Ontario, Canada", "linkedin", 2, None, None,
     _desc("Support our security operations centre.", ["Triage alerts", "Document incidents"],
           ["Networking fundamentals", "Interest in cybersecurity"])),
    ("Senior Software Developer", "Maple Byte Systems", "Ottawa, Ontario, Canada", "linkedin", 1, None, None,
     _desc("Lead development of our core platform.", ["Own architecture decisions"],
           ["8+ years of experience in software development"])),
    ("Software Engineer Intern", "Coastline Retail", "Toronto, Ontario, Canada", "linkedin", 1, None, None,
     _desc("Hybrid role, 3 days a week in our Toronto office.", ["Build features"], ["Java"])),
    ("Marketing Co-op", "Rideau Credit Union", "Ottawa, ON, Canada", "indeed", 3, 19, 19,
     _desc("Help run our social media.", ["Write posts"], ["Communication skills"])),
]

# Only found when you search, so a new search shows some NEW jobs.
NEW_JOBS = [
    ("Mobile Developer Co-op", "ByWard Apps", "Ottawa, Ontario, Canada", "indeed", 0, 23, 26,
     _desc("Build features for our iOS and Android apps with React Native.",
           ["Write JavaScript and TypeScript", "Ship releases with our software team"], ["JavaScript", "Git"])),
    ("IT Systems Co-op Student", "Outaouais Health", "Gatineau, QC, Canada", "glassdoor", 0, 22, 25,
     _desc("Keep our clinics' IT running.", ["Support users", "Patch Linux and Windows servers"], ["Networking basics"])),
    ("Engineering Intern", "Arbor Robotics", "Kanata, ON, Canada", "linkedin", 1, 25, 28,
     _desc("A software internship on our robotics platform team. You'll write software that drives our arms.",
           ["Write robot control software in Python and C++", "Test software on real hardware",
            "Improve our simulation software"], ["Python or C++", "Linux"])),
    ("Hardware Validation Intern", "Arbor Robotics", "Kanata, ON, Canada", "linkedin", 1, 24, 26,
     _desc("Validate circuit boards in our lab.", ["Run lab measurements", "Write test reports"],
           ["Electrical engineering student"])),
]


# Found by an earlier search and applied to since, with the stages each one went through (days ago).
APPLICATIONS = [
    (("Software Developer Co-op, Web", "Lansdowne Digital", "Ottawa, Ontario, Canada", "linkedin,indeed", 16, 25, 28,
      _desc("Build web software for museums and festivals.",
            ["Develop features in JavaScript and React", "Write REST APIs in Python", "Review code in Git"],
            ["JavaScript or Python", "Some SQL", "Interest in software for the arts"])),
     [(15, "saved"), (13, "applied"), (4, "interview")]),
    (("Software Intern - Full Stack", "Canal Commerce", "Remote, Canada", "linkedin", 12, 27, 31,
      _desc("This is a fully remote position on our checkout software team.",
            ["Build React pages and Python services", "Tune SQL queries"],
            ["Python and JavaScript", "Comfortable with Git and Docker"])),
     [(7, "applied")]),
    (("Software Test Co-op", "Glebe Medical Devices", "Ottawa, ON, Canada", "indeed", 18, 22, 24,
      _desc("Test the software in our patient monitors.",
            ["Write automated tests in Python", "Document results for regulators"],
            ["Python or Java", "Careful and organised"])),
     [(16, "applied"), (9, "rejected")]),
]


def _job(row: tuple) -> dict:
    title, company, location, sources, days, lo, hi, description = row
    job_id = make_job_id(title, company, location)
    return {
        "id": job_id, "sources": sources, "title": title, "company": company, "location": location,
        "url": f"https://example.com/jobs/{job_id}", "url_direct": None,
        "date_posted": (date.today() - timedelta(days=days)).isoformat(),
        "salary_min": lo * 2080 if lo else None, "salary_max": hi * 2080 if hi else None,
        "salary_currency": "CAD" if lo else None, "salary_text": None,
        # Jobs outside the Ottawa area can only have come from the remote search (see search_boards).
        "is_remote": 1 if "Remote" in location or not any(p in location for p in NEARBY) else 0,
        "job_type": "internship", "description": description,
    }


def seed() -> None:
    """Fill an empty database with the demo profile, two earlier searches, some applications and a tailored CV."""
    db.init()
    db.save_profile(PROFILE)
    now = datetime.now(timezone.utc)

    def ago(**delta) -> str:
        return (now - timedelta(**delta)).isoformat(timespec="seconds")

    first_search = db.create_search("month", 720, {"titles": ["Software Co-op"], "sites": PROFILE["sites"],
                                                   "company_pages": [], "label": "last month"})
    db.upsert_jobs(first_search, [_job(row) for row, _ in APPLICATIONS])
    db.finish_search(first_search, "done", len(APPLICATIONS), {})
    with db.connect() as conn:
        found = ago(days=16)
        conn.execute("UPDATE searches SET started_at=?, finished_at=?", (found, found))
        conn.execute("UPDATE jobs SET first_seen=?, last_seen=?", (found, found))
    for row, stages in APPLICATIONS:
        for days, stage in stages:
            db.set_job_status(_job(row)["id"], stage, at=ago(days=days))

    search_id = db.create_search("week", 168, {
        "titles": ["Software Intern", "Software Co-op", "IT Intern", "IT Co-op"],
        "sites": PROFILE["sites"], "company_pages": PROFILE["company_pages"], "label": "last week"})
    jobs = [_job(row) for row in JOBS]
    db.upsert_jobs(search_id, jobs)
    db.finish_search(search_id, "done", len(jobs), {})
    with db.connect() as conn:
        started = ago(hours=3)
        conn.execute("UPDATE searches SET started_at=?, finished_at=? WHERE id=?", (started, started, search_id))
        earlier = ago(days=3)
        for title in ("Software QA Intern", "Security Analyst Intern", "Junior Developer Co-op"):
            conn.execute("UPDATE jobs SET first_seen=? WHERE title=?", (earlier, title))
    for job in jobs:
        if job["title"] in ("IT Support Intern", "Cloud & IT Infrastructure Co-op"):
            db.set_job_status(job["id"], "saved", at=ago(hours=2))
    db.save_tailored(jobs[0]["id"], TAILORED)


NEARBY = ("Ottawa", "Kanata", "Gatineau")


def search_boards(sites, term, location, distance, country, hours, results, remote):
    """Stands in for the job boards: returns sample jobs that mention the search words. Like the real
    sites, the remote search also returns an office job elsewhere, which the remote check then filters out."""
    time.sleep(random.uniform(*DELAY))
    words = [w.lower() for w in term.split()]
    picked = []
    for job in (_job(row) for row in JOBS + NEW_JOBS):
        if not any(w in f"{job['title']} {job['description']}".lower() for w in words):
            continue
        nearby = any(place in job["location"] for place in NEARBY)
        if remote and (job["is_remote"] or not nearby):
            picked.append({**job, "is_remote": 1})  # what the sites' remote filter claims
        elif not remote and nearby and not job["is_remote"]:
            picked.append(job)
    return picked, {}


def fetch_company(url, profile, hours):
    time.sleep(random.uniform(*DELAY))
    return [_job(JOBS[0])]


TAILORED = {
    "fit_score": 82,
    "fit_summary": "Strong fit: your Python, SQL and Git experience and your co-op program match the core requirements. "
                   "Java is listed on your CV but not shown in any project.",
    "matched_requirements": ["Co-op program: BSc Computer Science (Co-op), Carleton",
                             "Python: automation script at the Tech Centre",
                             "Git and Docker: homelab and Campus Eats project", "REST APIs: Campus Eats (React + Flask)"],
    "gaps": ["PostgreSQL query tuning", "A Java project"],
    "changes": ["Led with the Python automation and REST API work", "Moved Projects above the help-desk bullets",
                "Used the posting's wording: 'REST APIs', 'CI'"],
    "cv": {
        "name": "Jordan Rivera", "headline": "Software Developer Co-op Candidate",
        "contact": ["Ottawa, ON", "jordan.rivera@example.com", "github.com/jordan-rivera-demo"],
        "summary": "Computer Science co-op student who builds and ships small web services: a React + Flask app with 300 "
                   "weekly users and Python automation that saves my team 5 hours a week.",
        "skills": ["Python", "SQL", "REST APIs", "Git", "Docker", "Linux", "Java", "JavaScript", "React"],
        "experience": [{"title": "IT Help Desk Assistant", "company": "Carleton Student Tech Centre", "location": "Ottawa, ON",
                        "dates": "Sep 2025 – Present",
                        "bullets": ["Automated laptop loan tracking with a Python script, saving 5 hours a week",
                                    "Resolved 40+ hardware, network and account tickets a week"]}],
        "education": [{"degree": "BSc Computer Science (Co-op)", "institution": "Carleton University", "location": "Ottawa",
                       "dates": "Expected 2028", "details": []}],
        "certifications": [],
        "extra_sections": [{"heading": "Projects", "items": [
            "Campus Eats: REST API in Flask with a React front end; 300 weekly users",
            "Homelab: Docker, Linux and a self-hosted Git server with CI on a Raspberry Pi"]}],
    },
}
