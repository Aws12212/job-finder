"""Scores each job against the profile: title, skills, experience, salary, filters."""
from __future__ import annotations

import re
from datetime import date

from .sources.common import ANNUAL_FACTOR, looks_remote

ABBREVIATIONS = {
    "sr": "senior", "jr": "junior", "eng": "engineer", "engr": "engineer", "dev": "developer",
    "mgr": "manager", "admin": "administrator", "asst": "assistant", "assoc": "associate",
    "rep": "representative", "tech": "technician", "coord": "coordinator", "spec": "specialist",
    "sw": "software",
}
# Level words are ignored when comparing titles; use "Exclude words" to filter seniority.
LEVEL_WORDS = {
    "senior", "junior", "lead", "principal", "staff", "head", "chief", "intern", "internship",
    "i", "ii", "iii", "iv", "1", "2", "3", "entry", "level", "mid", "associate",
}
STOPWORDS = {"and", "or", "of", "the", "a", "an", "for", "in", "at", "to", "with", "on", "&", "-", "/"}
# Jobs asking for more than this many years beyond your experience are filtered out
# (one year beyond is fine, two is flagged).
EXPERIENCE_SLACK = 2
# Below this, a title doesn't match what you're looking for.
TITLE_MATCH_MIN = 0.34
# Generic titles ("Engineering Intern", "Cloud Engineer Intern") get a second chance: if the start of the
# description mentions your job titles often enough, the job counts as a partial title match.
# Measured on a labelled search (see eval/): recall 41% -> 70% with precision 92% -> 95%.
DESCRIPTION_CHARS = 3000
DESCRIPTION_MENTIONS = 3


def count_mentions(text: str, terms: list[str]) -> int:
    """How often the terms appear as words. Short all-caps terms (IT, QA, AI) only count in capitals,
    so the word "it" isn't mistaken for IT."""
    count = 0
    for term in terms:
        for alt in alternatives(term):
            if alt.isupper() and len(alt) <= 3:
                count += len(re.findall(rf"(?<![A-Za-z0-9]){re.escape(alt)}(?![A-Za-z0-9])", text))
            else:
                words = r"\s+".join(re.escape(w) for w in alt.lower().split())
                count += len(re.findall(rf"(?<![a-z0-9]){words}(?:s|es)?(?![a-z0-9])", text.lower()))
    return count


def _tokens(text: str) -> list[str]:
    out = []
    for t in re.findall(r"[a-z0-9+#]+(?:\.[a-z0-9]+)*", (text or "").lower()):
        t = ABBREVIATIONS.get(t, t)
        if t in STOPWORDS or t in LEVEL_WORDS:
            continue
        out.append(t)
    return out


def _stem(t: str) -> str:
    return t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t


def title_similarity(job_title: str, desired_titles: list[str]) -> float:
    """0..1 — share of a desired title's words found in the job title (best desired title)."""
    job_tokens = {_stem(t) for t in _tokens(job_title)}
    best = 0.0
    for desired in desired_titles:
        if not desired.strip():
            continue
        # Whole words only: "IT" must not match inside "Cybersecurity".
        if term_in_title(desired, job_title):
            return 1.0
        d = [_stem(t) for t in _tokens(desired)]
        if not d:
            continue
        best = max(best, sum(1 for t in d if t in job_tokens) / len(d))
    return best


def _clean(items) -> list[str]:
    return [str(t).strip() for t in items or [] if str(t).strip()]


def alternatives(term: str) -> list[str]:
    """ "Intern / Co-op" (or "Intern or Co-op") means either word will do."""
    return [a.strip() for a in re.split(r"\s*/\s*|\s*\|\s*|\s+or\s+", term, flags=re.I) if a.strip()] or [term]


def term_in_title(term: str, job_title: str) -> bool:
    """Whole-word match that also accepts plurals and "-ship" ("Intern" matches "Internship").
    A term with alternatives ("Intern / Co-op") matches if any of them does."""
    title = (job_title or "").lower()
    for alt in alternatives(term):
        words = r"\s+".join(re.escape(w) for w in alt.lower().split())
        if not words or re.search(rf"(?<![a-z0-9]){words}(?:s|es|ship|ships)?(?![a-z0-9])", title):
            return True
    return False


def title_fit(job_title: str, profile: dict) -> tuple[float | None, list[str]]:
    """How a job title fits the profile's titles. Returns (score 0..1 or None, missing must-have words).
    Job titles are alternatives (any one is enough); must-have words are all required."""
    titles = _clean(profile.get("titles"))
    required = _clean(profile.get("required_terms"))
    missing = [t for t in required if not term_in_title(t, job_title)]
    if titles:
        return title_similarity(job_title, titles), missing
    if required:
        return (len(required) - len(missing)) / len(required), missing
    return None, missing


def search_queries(profile: dict) -> list[str]:
    """What to type into the job sites: each title combined with every must-have word,
    or just the must-have words together when there are no titles. A must-have word with
    alternatives ("Intern / Co-op") gives one query per alternative."""
    titles = _clean(profile.get("titles"))
    required = _clean(profile.get("required_terms"))
    combos: list[list[str]] = [[]]
    for term in required:
        combos = [c + [alt] for c in combos for alt in alternatives(term)]
    queries: list[str] = []
    for title in titles or [""]:
        for combo in combos:
            extra = [w for w in combo if not (title and term_in_title(w, title))]
            q = " ".join([title, *extra]).strip()
            if q and q.lower() not in (x.lower() for x in queries):
                queries.append(q)
    return queries


def user_experience_years(profile: dict) -> float | None:
    """Years plus months of experience, as years (1 year 6 months -> 1.5)."""
    def num(v):
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    years, months = num(profile.get("years_experience")), num(profile.get("experience_months"))
    if years is None and months is None:
        return None
    return (years or 0) + (months or 0) / 12


def skill_in_text(skill: str, text_lower: str) -> bool:
    s = skill.lower().strip()
    if not s:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])"
    return re.search(pattern, text_lower) is not None


_YEARS_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b[^.\n]{0,50}?experience",
    re.IGNORECASE,
)


def required_years(description: str) -> int | None:
    found = [int(m.group(1)) for m in _YEARS_RE.finditer(description or "")]
    found = [y for y in found if 0 < y <= 20]
    return min(found) if found else None


def user_min_annual(profile: dict) -> float | None:
    raw = profile.get("min_salary")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return value * ANNUAL_FACTOR.get(profile.get("salary_interval") or "yearly", 1)


def evaluate(job: dict, profile: dict, cutoff: date | None = None) -> dict:
    titles = _clean(profile.get("titles"))
    skills = _clean(profile.get("skills"))
    description = job.get("description") or ""
    text = f"{job.get('title', '')}\n{description}".lower()

    title_score, missing_terms = title_fit(job.get("title", ""), profile)
    title_from_description = 0
    if titles and title_score is not None and title_score < TITLE_MATCH_MIN and description:
        mentions = count_mentions(description[:DESCRIPTION_CHARS], titles)
        if mentions >= DESCRIPTION_MENTIONS:
            title_score, title_from_description = 0.5, mentions
    matched = [s for s in skills if skill_in_text(s, text)]
    skill_score = min(1.0, len(matched) / min(len(skills), 8)) if skills else None
    if skill_score is not None and not description.strip():
        # No description to check skills against: assume an average fit rather than a perfect one.
        skill_score = max(skill_score, 0.4)

    if title_score is None and skill_score is None:
        score = 50.0
    elif title_score is None:
        score = skill_score * 100
    elif skill_score is None:
        score = title_score * 100
    else:
        score = 100 * (0.45 * title_score + 0.55 * skill_score)

    warnings: list[str] = []
    req = required_years(description)
    user_years = user_experience_years(profile)
    if req is not None and user_years is not None and req > user_years + 1:
        score -= 15
        warnings.append(f"Asks for {req}+ years of experience")
    if not description.strip():
        warnings.append("No description — open the posting to check")

    # Filters: a job that fails one is hidden unless "Show filtered" is on.
    filtered: str | None = None
    job_top_pay = job.get("salary_max") or job.get("salary_min")
    min_annual = user_min_annual(profile)
    salary_ok = None
    if job_top_pay:
        salary_ok = True if not min_annual else job_top_pay >= min_annual
        if salary_ok is False:
            filtered = "Pays below your minimum"
    elif profile.get("hide_no_salary"):
        filtered = "No salary listed"

    title_l = (job.get("title") or "").lower()
    for kw in _clean(profile.get("exclude_keywords")):
        # "Senior" also skips "Sr." / "Sr", "Junior" also skips "Jr.".
        variants = {kw.lower()} | {abbr for abbr, full in ABBREVIATIONS.items() if full == kw.lower()}
        if any(skill_in_text(v, title_l) for v in variants):
            filtered = f"Title contains “{kw}”"
            break

    if cutoff and job.get("date_posted"):
        try:
            if date.fromisoformat(job["date_posted"][:10]) < cutoff:
                filtered = "Older than the selected period"
        except ValueError:
            pass

    if missing_terms and not filtered:
        filtered = f"Title doesn't include “{missing_terms[0]}”"
    if titles and title_score is not None and title_score < TITLE_MATCH_MIN and not filtered:
        filtered = "Title doesn't match what you're looking for"
    if req is not None and user_years is not None and req > user_years + EXPERIENCE_SLACK and not filtered:
        filtered = f"Asks for {req}+ years of experience"

    # Location. Jobs from the city search are trusted (the sites apply your radius, so suburbs
    # like Kanata count). Jobs from the remote search must really be remote: the sites' remote
    # filter also returns office jobs in other cities.
    location = job.get("location") or ""
    city = (profile.get("location") or "").split(",")[0].strip().lower()
    near = bool(city) and city in location.lower()
    really_remote = bool(job.get("is_remote")) and looks_remote(location, job.get("title"), description)
    if not filtered:
        if job.get("is_remote") and not really_remote and not near:
            filtered = "Not in your area, and not remote"
        elif profile.get("work_mode") == "remote" and not really_remote:
            filtered = "Not remote"

    score = max(0, min(100, round(score)))
    return {
        "score": score,
        "label": "Strong" if score >= 70 else "Good" if score >= 45 else "Weak",
        "matched_skills": matched,
        "missing_terms": missing_terms,
        "is_remote": 1 if really_remote else 0,
        "title_match": round((title_score or 0) * 100),
        "title_from_description": title_from_description,
        "required_years": req,
        "warnings": warnings,
        "salary_ok": salary_ok,
        "filtered": filtered,
    }
