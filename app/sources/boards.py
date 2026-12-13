"""Big job boards (Indeed, LinkedIn, Glassdoor, ZipRecruiter, Google Jobs, ...) via JobSpy."""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

from .common import is_http_url, looks_remote, make_job_id

# key -> (label, hint)
BOARD_SITES: dict[str, tuple[str, str]] = {
    "indeed": ("Indeed", "Most countries"),
    "linkedin": ("LinkedIn", "Worldwide"),
    "google": ("Google Jobs", "Covers company career sites (Workday, iCIMS, Taleo...), but Google often blocks it"),
    "glassdoor": ("Glassdoor", "Major countries"),
    "zip_recruiter": ("ZipRecruiter", "USA and Canada only"),
    "bayt": ("Bayt", "Middle East"),
    "naukri": ("Naukri", "India"),
    "hellowork": ("HelloWork", "France"),
    "bdjobs": ("BDJobs", "Bangladesh"),
}

MULTIWORD_COUNTRIES = {
    "costarica": "Costa Rica",
    "czechrepublic": "Czech Republic",
    "hongkong": "Hong Kong",
    "newzealand": "New Zealand",
    "saudiarabia": "Saudi Arabia",
    "southafrica": "South Africa",
    "southkorea": "South Korea",
    "unitedarabemirates": "United Arab Emirates",
    "uk": "United Kingdom",
    "usa": "United States",
}


def country_name(value: str) -> str:
    return MULTIWORD_COUNTRIES.get(value, value.title())


def countries() -> list[dict[str, str]]:
    from jobspy.model import Country

    out = []
    for c in Country:
        value = c.value if isinstance(c.value, str) else str(c.value[0]).split(",")[0]
        out.append({"value": value, "label": country_name(value)})
    return sorted(out, key=lambda c: c["label"])


def _clean(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        import pandas as pd

        if v is pd.NaT:
            return None
    except Exception:  # pragma: no cover
        pass
    return v


def _enum_val(v: Any) -> Any:
    return getattr(v, "value", v)


def _format_location(loc: Any) -> str:
    if not loc:
        return ""
    if isinstance(loc, str):
        return loc
    if isinstance(loc, dict):
        country = _enum_val(loc.get("country"))
        if isinstance(country, (list, tuple)):
            country = country[0]
        if isinstance(country, str):
            country = country.split(",")[0]
            country = country.upper() if len(country) <= 3 else country_name(country)
        parts = [loc.get("city"), loc.get("state")]
        if not loc.get("state") and country:
            parts.append(country)
        return ", ".join(str(p) for p in parts if p)
    return str(loc)


def _to_job(row: dict, site: str) -> dict | None:
    title = _clean(row.get("title"))
    if not title:
        return None
    company = _clean(row.get("company")) or ""
    location = _format_location(_clean(row.get("location")))
    posted = _clean(row.get("date_posted"))
    if isinstance(posted, (date, datetime)):
        posted = posted.isoformat()[:10]
    elif posted is not None:
        posted = str(posted)[:10]
    job_types = _clean(row.get("job_type"))
    if isinstance(job_types, (list, tuple)):
        job_types = ", ".join(str(_enum_val(j)) for j in job_types if j)
    salary_min = _clean(row.get("min_amount"))
    salary_max = _clean(row.get("max_amount"))
    url = _clean(row.get("job_url"))
    url_direct = _clean(row.get("job_url_direct"))
    return {
        "id": make_job_id(title, company, location),
        "sources": site,
        "title": str(title).strip(),
        "company": str(company).strip(),
        "location": location,
        "url": url if is_http_url(url) else None,
        "url_direct": url_direct if is_http_url(url_direct) else None,
        "date_posted": posted,
        # enforce_annual_salary=True means these are yearly figures already
        "salary_min": float(salary_min) if salary_min is not None else None,
        "salary_max": float(salary_max) if salary_max is not None else None,
        "salary_currency": _clean(row.get("currency")),
        "salary_text": None,
        "is_remote": 1 if _clean(row.get("is_remote")) else 0,
        "job_type": job_types or None,
        "description": _clean(row.get("description")) or "",
    }


def search_boards(
    sites: list[str],
    term: str,
    location: str,
    distance: int,
    country: str,
    hours: int | None,
    results: int,
    remote: bool,
) -> tuple[list[dict], dict[str, str]]:
    """Run one search term across the chosen boards. Returns (jobs, errors_by_site)."""
    from jobspy import scrape_jobs

    errors: dict[str, str] = {}
    sites = [s for s in sites if s in BOARD_SITES]
    if "zip_recruiter" in sites and country not in ("usa", "canada"):
        sites.remove("zip_recruiter")
    if not sites:
        return [], errors

    if remote:
        where = country_name(country)
        google_term = f"remote {term} jobs in {where}"
    else:
        where = location
        google_term = f"{term} jobs near {location}" if location else f"{term} jobs"

    try:
        df = scrape_jobs(
            site_name=sites,
            search_term=term,
            google_search_term=google_term,
            location=where or None,
            distance=distance,
            is_remote=remote,
            results_wanted=results,
            country_indeed=country,
            hours_old=hours,
            fetch_description=True,
            description_format="markdown",
            enforce_annual_salary=True,
            verbose=0,
        )
    except Exception as e:  # one failing search should not kill the whole run
        return [], {",".join(sites): f"{type(e).__name__}: {e}"}

    for site, err in (df.attrs.get("errors") or {}).items():
        errors[site] = str(err)

    city = (location or "").split(",")[0].strip().lower()
    jobs = []
    for row in df.to_dict(orient="records"):
        job = _to_job(row, str(row.get("site") or "board"))
        if not job:
            continue
        site_says_remote = bool(job["is_remote"])
        job["is_remote"] = 1 if site_says_remote or looks_remote(job["location"], job["title"], job["description"]) else 0
        if remote and not job["is_remote"] and not (city and city in job["location"].lower()):
            # The sites' remote filter isn't reliable (LinkedIn also returns office jobs in other
            # cities), so from the remote search keep only jobs that really are remote.
            continue
        jobs.append(job)
    return jobs, errors
