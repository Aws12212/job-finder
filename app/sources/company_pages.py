"""Company career sites: Workday, Greenhouse, Lever and Ashby (their public job feeds)."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

from ..matching import search_queries, title_fit
from .boards import country_name
from .common import HTTP_HEADERS, annualize, html_to_text, make_job_id

if TYPE_CHECKING:
    import requests  # imported where it's used, so the demo server can do without it

TIMEOUT = 20
MAX_DETAIL_FETCHES = 40
TITLE_THRESHOLD = 0.5

_WORKDAY_RE = re.compile(
    r"^https?://(?P<host>(?P<tenant>[\w-]+)\.(?P<wd>wd\d+)\.myworkdayjobs\.com)"
    r"(?:/(?P<lang>[a-z]{2}-[A-Z]{2}))?/(?P<site>[^/?#]+)",
)


def detect(url: str) -> dict | None:
    """Recognise a career-page URL. Returns {'type', 'name', ...} or None."""
    url = (url or "").strip()
    if not url:
        return None
    if not url.lower().startswith("http"):
        url = "https://" + url
    m = _WORKDAY_RE.match(url)
    if m:
        return {"type": "workday", "name": m["tenant"], "host": m["host"], "tenant": m["tenant"],
                "site": m["site"], "lang": m["lang"] or "", "url": url}
    p = urlparse(url)
    host = p.netloc.lower()
    parts = [x for x in p.path.split("/") if x]
    if "greenhouse.io" in host:
        token = parse_qs(p.query).get("for", [None])[0] or (parts[0] if parts and parts[0] != "embed" else None)
        if token:
            return {"type": "greenhouse", "name": token, "token": token, "url": url}
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and parts:
        api = "https://api.eu.lever.co" if ".eu." in host else "https://api.lever.co"
        return {"type": "lever", "name": parts[0], "company": parts[0], "api": api, "url": url}
    if host == "jobs.ashbyhq.com" and parts:
        return {"type": "ashby", "name": parts[0], "org": parts[0], "url": url}
    return None


def _city(location: str) -> str:
    return (location or "").split(",")[0].strip().lower()


COUNTRY_ALIASES = {
    "usa": ["united states", "usa", "us", "u.s.", "america"],
    "uk": ["united kingdom", "uk", "gb", "great britain", "england", "scotland", "wales"],
    "unitedarabemirates": ["united arab emirates", "uae"],
}


def _mentions(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text) is not None


def remote_open_to_me(job_location: str, profile: dict) -> bool:
    """A remote job counts only if it isn't tied to another country."""
    loc = (job_location or "").lower()
    if re.search(r"anywhere|worldwide|global", loc):
        return True
    if not re.sub(r"remote|hybrid|[^a-z]", "", loc):
        return True  # just "Remote"
    country = profile.get("country") or "usa"
    aliases = COUNTRY_ALIASES.get(country, [country_name(country).lower(), country])
    city = _city(profile.get("location") or "")
    return any(_mentions(loc, a) for a in aliases) or bool(city and city in loc)


def location_ok(job_location: str, is_remote: bool, profile: dict) -> bool:
    mode = profile.get("work_mode") or "both"
    loc = (job_location or "").lower()
    remote = (is_remote or "remote" in loc) and remote_open_to_me(loc, profile)
    if mode == "remote":
        return remote
    city = _city(profile.get("location") or "")
    in_city = not city or city in loc
    return in_city or (mode == "both" and remote)


def _title_ok(title: str, profile: dict) -> bool:
    """Company pages list every opening, so keep only titles that fit (all must-have words, and
    close to one of the job titles)."""
    score, missing = title_fit(title, profile)
    return not missing and (score is None or score >= TITLE_THRESHOLD)


def _too_old(posted: date | None, hours: int | None) -> bool:
    if not posted or not hours:
        return False
    return posted < (datetime.now(timezone.utc) - timedelta(hours=hours)).date()


def _iso_date(value: str | int | float | None) -> date | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _job(title, company, location, url, posted: date | None, description, source, remote=False,
         salary_min=None, salary_max=None, currency=None, salary_text=None, job_type=None) -> dict:
    return {
        "id": make_job_id(title, company, location),
        "sources": source,
        "title": title.strip(),
        "company": company,
        "location": location or "",
        "url": url,
        "url_direct": url,
        "date_posted": posted.isoformat() if posted else None,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": currency,
        "salary_text": salary_text,
        "is_remote": 1 if remote or "remote" in (location or "").lower() else 0,
        "job_type": job_type,
        "description": description or "",
    }


# ---------------- Workday ----------------

def _workday_days_ago(posted_on: str) -> int | None:
    s = (posted_on or "").lower()
    if "today" in s:
        return 0
    if "yesterday" in s:
        return 1
    m = re.search(r"(\d+)\+?\s*days?", s)
    return int(m.group(1)) + (1 if "+" in s else 0) if m else None


def fetch_workday(page: dict, profile: dict, hours: int | None, session: requests.Session) -> list[dict]:
    base = f"https://{page['host']}/wday/cxs/{page['tenant']}/{page['site']}"
    public_base = f"https://{page['host']}" + (f"/{page['lang']}" if page["lang"] else "") + f"/{page['site']}"
    company = page["tenant"].replace("-", " ").title()

    candidates: dict[str, dict] = {}
    for term in search_queries(profile) or [""]:
        offset = 0
        while offset < 200:
            r = session.post(
                f"{base}/jobs",
                json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term},
                timeout=TIMEOUT,
            )
            r.raise_for_status()
            postings = r.json().get("jobPostings") or []
            for p in postings:
                title = p.get("title") or ""
                path = p.get("externalPath")
                if not path or path in candidates or not _title_ok(title, profile):
                    continue
                days = _workday_days_ago(p.get("postedOn") or "")
                posted = date.today() - timedelta(days=days) if days is not None else None
                if _too_old(posted, hours):
                    continue
                candidates[path] = {"title": title, "location": p.get("locationsText") or "", "posted": posted}
            if len(postings) < 20:
                break
            offset += 20

    from requests import RequestException

    def details(path: str) -> dict:
        try:
            r = session.get(f"{base}{path}", timeout=TIMEOUT)
            r.raise_for_status()
            return r.json().get("jobPostingInfo") or {}
        except (RequestException, ValueError):
            return {}

    selected = list(candidates.items())[:MAX_DETAIL_FETCHES]
    with ThreadPoolExecutor(max_workers=4) as pool:
        infos = list(pool.map(details, [path for path, _ in selected]))

    jobs = []
    for (path, c), info in zip(selected, infos, strict=True):
        locations = [info.get("location") or c["location"]] + list(info.get("additionalLocations") or [])
        location = "; ".join(x for x in locations if x)
        remote = "remote" in (info.get("remoteType") or "").lower()
        if not location_ok(location, remote, profile):
            continue
        posted = _iso_date(info.get("startDate")) or c["posted"]
        jobs.append(_job(
            title=info.get("title") or c["title"], company=company, location=location,
            url=info.get("externalUrl") or f"{public_base}{path}", posted=posted,
            description=html_to_text(info.get("jobDescription")), source="workday", remote=remote,
            job_type=info.get("timeType"),
        ))
    return jobs


# ---------------- Greenhouse ----------------

def fetch_greenhouse(page: dict, profile: dict, hours: int | None, session: requests.Session) -> list[dict]:
    r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{page['token']}/jobs",
                    params={"content": "true"}, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    company = data.get("name") or page["token"].replace("-", " ").title()
    jobs = []
    for j in data.get("jobs") or []:
        title = j.get("title") or ""
        location = (j.get("location") or {}).get("name") or ""
        posted = _iso_date(j.get("first_published") or j.get("updated_at"))
        if not _title_ok(title, profile) or _too_old(posted, hours) or not location_ok(location, False, profile):
            continue
        jobs.append(_job(title, j.get("company_name") or company, location, j.get("absolute_url"),
                         posted, html_to_text(j.get("content")), "greenhouse"))
    return jobs


# ---------------- Lever ----------------

_LEVER_INTERVAL = {"per-year-salary": "yearly", "per-month-salary": "monthly",
                   "per-week-salary": "weekly", "per-day-wage": "daily", "per-hour-wage": "hourly"}


def fetch_lever(page: dict, profile: dict, hours: int | None, session: requests.Session) -> list[dict]:
    r = session.get(f"{page['api']}/v0/postings/{page['company']}", params={"mode": "json"}, timeout=TIMEOUT)
    r.raise_for_status()
    company = page["company"].replace("-", " ").title()
    jobs = []
    for j in r.json() or []:
        title = j.get("text") or ""
        cats = j.get("categories") or {}
        location = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        remote = (j.get("workplaceType") or "") == "remote"
        posted = _iso_date(j.get("createdAt"))
        if not _title_ok(title, profile) or _too_old(posted, hours) or not location_ok(location, remote, profile):
            continue
        parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            parts.append(f"\n## {lst.get('text', '')}\n{html_to_text(lst.get('content'))}")
        parts.append(j.get("additionalPlain") or "")
        sal = j.get("salaryRange") or {}
        interval = _LEVER_INTERVAL.get(sal.get("interval") or "", "yearly")
        jobs.append(_job(
            title, company, location, j.get("hostedUrl"), posted, "\n".join(p for p in parts if p),
            "lever", remote=remote, salary_min=annualize(sal.get("min"), interval),
            salary_max=annualize(sal.get("max"), interval), currency=sal.get("currency"),
            job_type=cats.get("commitment"),
        ))
    return jobs


# ---------------- Ashby ----------------

_ASHBY_INTERVAL = {"1 YEAR": "yearly", "1 MONTH": "monthly", "1 WEEK": "weekly", "1 DAY": "daily", "1 HOUR": "hourly"}


def fetch_ashby(page: dict, profile: dict, hours: int | None, session: requests.Session) -> list[dict]:
    r = session.get(f"https://api.ashbyhq.com/posting-api/job-board/{page['org']}",
                    params={"includeCompensation": "true"}, timeout=TIMEOUT)
    r.raise_for_status()
    company = page["org"].replace("-", " ").title()
    jobs = []
    for j in r.json().get("jobs") or []:
        if j.get("isListed") is False:
            continue
        title = j.get("title") or ""
        location = j.get("location") or ""
        extra = [a.get("location") for a in j.get("secondaryLocations") or [] if a.get("location")]
        if extra:
            location = "; ".join([location] + extra)
        remote = bool(j.get("isRemote"))
        posted = _iso_date(j.get("publishedAt"))
        if not _title_ok(title, profile) or _too_old(posted, hours) or not location_ok(location, remote, profile):
            continue
        comp = j.get("compensation") or {}
        smin = smax = currency = None
        for c in comp.get("summaryComponents") or []:
            if (c.get("compensationType") or "").lower() == "salary":
                interval = _ASHBY_INTERVAL.get(c.get("interval") or "", "yearly")
                smin, smax = annualize(c.get("minValue"), interval), annualize(c.get("maxValue"), interval)
                currency = c.get("currencyCode")
                break
        jobs.append(_job(
            title, company, location, j.get("jobUrl"), posted,
            j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")), "ashby", remote=remote,
            salary_min=smin, salary_max=smax, currency=currency,
            salary_text=comp.get("compensationTierSummary"), job_type=j.get("employmentType"),
        ))
    return jobs


FETCHERS = {"workday": fetch_workday, "greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}


def fetch_company(url: str, profile: dict, hours: int | None) -> list[dict]:
    page = detect(url)
    if not page:
        raise ValueError("Not a recognised Workday, Greenhouse, Lever or Ashby careers URL")
    import requests

    with requests.Session() as session:
        session.headers.update(HTTP_HEADERS)
        return FETCHERS[page["type"]](page, profile, hours, session)
