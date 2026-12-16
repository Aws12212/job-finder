"""Helpers shared by every job source."""
from __future__ import annotations

import hashlib
import html
import re

# Multipliers that turn a pay rate into a yearly figure.
ANNUAL_FACTOR = {
    "yearly": 1,
    "monthly": 12,
    "weekly": 52,
    "daily": 260,
    "hourly": 2080,
}

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def make_job_id(title: str, company: str | None, location: str | None) -> str:
    """Same job posted on several sites gets the same id, so it is listed once."""
    city = norm((location or "").split(",")[0])
    key = f"{norm(title)}|{norm(company)}|{city}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def html_to_text(raw: str | None) -> str:
    if not raw:
        return ""
    from markdownify import markdownify  # only needed for real postings

    text = markdownify(html.unescape(raw), heading_style="ATX", strip=["img", "script", "style"])
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def annualize(amount: float | None, interval: str | None) -> float | None:
    if amount is None:
        return None
    return round(float(amount) * ANNUAL_FACTOR.get((interval or "yearly").lower(), 1), 2)


def is_http_url(url: str | None) -> bool:
    return bool(url) and url.lower().startswith(("http://", "https://"))


# "Remote" in a job's location or title, or a clear statement in its description. Plain "remote"
# in a description isn't enough ("remote access", "remote monitoring"), and hybrid isn't remote.
_REMOTE_SHORT = re.compile(r"\b(remote|work from home|wfh|t[ée]l[ée]travail)\b", re.I)
# Not after "Remote position: Hybrid" ...
_NOT_REALLY = r"(?!\s*[:\-–]?\s*(?:hybrid|no\b|n/a|on[- ]?site|in[- ]?office|partial))"
# ... or "work from home 2 days a week".
_PART_TIME_HOME = r"(?!\s+(?:\d|one|two|three|four|up to|some|part|occasionally|on (?:mon|tue|wed|thu|fri)))"
_REMOTE_DESC = re.compile(
    rf"\b(?:fully remote|100\s?% remote|remote[- ]first|"
    rf"remote position{_NOT_REALLY}|remote role{_NOT_REALLY}|remote opportunity{_NOT_REALLY}|"
    rf"(?:role|position|job) is (?:fully )?remote(?!\s*-?\s*(?:friendly|eligible\s+in\s+part))|"
    rf"work (?:fully )?from home{_PART_TIME_HOME}|work remotely{_PART_TIME_HOME}|"
    rf"t[ée]l[ée]travail (?:complet|à 100)|"
    rf"(?:work\s+)?location\s*:\s*[^\n.]{{0,40}}?\bremote\b)",  # "Work Location: Remote"
    re.I,
)
# Unmistakably remote, even if the description also talks about hybrid work elsewhere.
_STRONG_REMOTE = re.compile(r"\b(?:fully remote|100\s?% remote|remote[- ]first|t[ée]l[ée]travail (?:complet|à 100))\b", re.I)
# The role itself is hybrid or office-based ("hybrid with 2-3 days in-office"); beats boilerplate such as
# "the flexibility to work remotely or at any of our offices". "Hybrid cloud" doesn't count.
_HYBRID = re.compile(
    r"\bhybrid(?:e)?\b(?!\s+(?:cloud|it|infrastructure|environments?\s+(?:across|spanning)))|"
    r"\bdays?\s+(?:a|per)\s+week\s+(?:in|at)\s+(?:the|our)\s+office|\bdays?\s+in[- ]office\b|"
    r"\bin\s+the\s+office\s+at\s+least\b",
    re.I,
)


def looks_remote(location: str | None, title: str | None, description: str | None) -> bool:
    if _REMOTE_SHORT.search(location or "") or _REMOTE_SHORT.search(title or ""):
        return True
    description = description or ""
    if _STRONG_REMOTE.search(description):
        return True
    return bool(_REMOTE_DESC.search(description)) and not _HYBRID.search(description)
