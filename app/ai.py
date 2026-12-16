"""Claude-powered steps: reading the CV into a profile, and tailoring the CV to a job."""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel

from .config import ai_enabled, claude_effort, claude_model

# Models that accept the server-side refusal fallback ("fallbacks": "default").
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}


class AIError(Exception):
    pass


# ---------- structured CV ----------

class ExperienceItem(BaseModel):
    title: str
    company: str
    location: str
    dates: str
    bullets: list[str]


class EducationItem(BaseModel):
    degree: str
    institution: str
    location: str
    dates: str
    details: list[str]


class ExtraSection(BaseModel):
    heading: str
    items: list[str]


class CV(BaseModel):
    name: str
    headline: str
    contact: list[str]
    summary: str
    skills: list[str]
    experience: list[ExperienceItem]
    education: list[EducationItem]
    certifications: list[str]
    extra_sections: list[ExtraSection]


class ProfileSuggestion(BaseModel):
    cv: CV
    suggested_titles: list[str]
    key_skills: list[str]
    years_experience: int
    location: str


class TailoredCV(BaseModel):
    fit_score: int
    fit_summary: str
    matched_requirements: list[str]
    gaps: list[str]
    changes: list[str]
    cv: CV


EXTRACT_SYSTEM = """You read a candidate's CV and turn it into structured data for a personal job-search app.

Copy the CV faithfully: keep the candidate's own wording for bullets, keep every role, date and qualification, and add nothing that isn't in the CV. Use an empty string or empty list when something is missing. Put contact details (email, phone, city, LinkedIn, website) in `contact`. Sections that don't fit the other fields (projects, languages, volunteering, awards, publications) go in `extra_sections`.

Also suggest:
- suggested_titles: 3-6 job titles this person could realistically apply for now, written the way they'd be typed into a job-board search (e.g. "Data Analyst", not "Data Analyst - Healthcare - Hybrid").
- key_skills: 10-30 short skill keywords as they'd appear in job ads: tools, technologies, methods, certifications, domain skills. Use the common spelling (e.g. "Excel", "Power BI", "Project Management").
- years_experience: total years of relevant professional experience, rounded down.
- location: the candidate's city from the CV, or an empty string."""

# Shared by the API tailoring call and the "Copy for Claude" prompt.
TAILOR_RULES = """Honesty comes first, because a CV with invented content can cost the candidate the job:
- Use only facts present in the candidate's original CV. Never invent employers, job titles, dates, degrees, certifications, tools, metrics or responsibilities.
- You may rephrase, reorder, merge or trim bullets; put the most relevant experience and skills first; and use the posting's vocabulary for things the candidate has genuinely done (CV: "built dashboards in Power BI"; posting: "data visualization" -> "Built data visualization dashboards in Power BI").
- Keep past job titles, employers and dates exactly as in the original.
- When the posting asks for something the CV doesn't show, leave it out of the CV and list it under gaps, so the candidate can decide whether it honestly applies to them.

How to tailor:
- headline: the posting's role title if the candidate's background genuinely supports it; otherwise their closest honest title.
- summary: 2-4 sentences aimed at this role and company, grounded in the CV.
- skills: lead with the skills the posting asks for that the candidate has; drop clearly irrelevant ones; about 10-20 in total.
- experience: keep every role. Within each role, order bullets by relevance to the posting and reword them to stress results and the posting's keywords. Trim bullets that don't help for this job, keeping at least one per role; older or unrelated roles can be shortened.
- Keep education and certifications; trim extra sections that don't help.
- Write in the same language as the original CV, and aim for something that fits on 1-2 pages."""

TAILOR_SYSTEM = f"""You are an expert CV writer. You help a candidate adapt their CV to one specific job posting so it does better with recruiters and applicant tracking systems (ATS). The candidate applies on their own; you only produce the CV.

{TAILOR_RULES}

Also return:
- fit_score: 0-100 for how well the candidate's real background meets the posting's requirements (not how polished the new CV is).
- fit_summary: one or two plain sentences on the fit.
- matched_requirements: the posting's main requirements the candidate meets, each with brief evidence from the CV.
- gaps: the posting's requirements the CV doesn't show.
- changes: a short list of what you changed and why."""

T = TypeVar("T", bound=BaseModel)


def _call(system: list[dict], user: str, schema: type[T]) -> T:
    if not ai_enabled():
        raise AIError("Add your Claude API key in the Profile tab to use AI features.")
    import anthropic  # only when it's used: it's slow to load, and not installed on the demo server

    model = claude_model()
    extra = {}
    if model in FALLBACK_MODELS:
        # If the main model declines, the API retries on a fallback model in the same call.
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.parse(
            model=model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": claude_effort()},
            output_format=schema,
            **extra,
        )
    except anthropic.AuthenticationError:
        raise AIError("Your Claude API key was rejected. Check it in the Profile tab.") from None
    except anthropic.PermissionDeniedError:
        raise AIError("Your Claude API key doesn't have access to this model.") from None
    except anthropic.NotFoundError:
        raise AIError(f"Model '{model}' wasn't found. Check CLAUDE_MODEL in your .env file.") from None
    except anthropic.RateLimitError:
        raise AIError("Claude is rate-limiting requests. Wait a minute and try again.") from None
    except anthropic.BadRequestError as e:
        raise AIError(f"Claude rejected the request: {e.message}") from None
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API error ({e.status_code}). Try again shortly.") from None
    except anthropic.APIConnectionError:
        raise AIError("Couldn't reach the Claude API. Check your internet connection.") from None

    if response.stop_reason == "refusal":
        raise AIError("Claude declined this request.")
    if response.stop_reason == "max_tokens":
        raise AIError("The response was cut off because it ran too long. Try again.")
    parsed = response.parsed_output
    if parsed is None:
        raise AIError("Claude's response couldn't be read. Try again.")
    return parsed


def analyze_cv(cv_text: str) -> ProfileSuggestion:
    return _call(
        system=[{"type": "text", "text": EXTRACT_SYSTEM}],
        user=f"<cv>\n{cv_text}\n</cv>",
        schema=ProfileSuggestion,
    )


def tailor_cv(cv_text: str, job: dict) -> TailoredCV:
    return _call(
        system=[
            {"type": "text", "text": TAILOR_SYSTEM},
            # The CV is the same for every job, so it's cached between tailoring requests.
            {"type": "text", "text": f"<original_cv>\n{cv_text}\n</original_cv>",
             "cache_control": {"type": "ephemeral"}},
        ],
        user=f"<job_posting>\n{_posting_text(job)}\n</job_posting>\n\nTailor the CV to this job posting.",
        schema=TailoredCV,
    )


def _posting_text(job: dict, with_link: bool = False) -> str:
    link = job.get("url_direct") or job.get("url")
    return (
        f"Job title: {job.get('title') or ''}\n"
        f"Company: {job.get('company') or ''}\n"
        f"Location: {job.get('location') or ''}\n"
        + (f"Link: {link}\n" if with_link and link else "")
        + f"\n{job.get('description') or '(No description was available for this posting.)'}"
    )


MAX_PROMPT_JOBS = 5


def chat_prompt(cv_text: str, jobs: list[dict]) -> str:
    """A message to paste into Claude (claude.ai or the Claude app), so tailoring runs on the
    user's Claude subscription instead of the API."""
    many = len(jobs) > 1
    if many:
        intro = "I'm applying for the jobs below and would like a separate version of my CV tailored to each one."
        reply = "For each job, in order, reply with:"
        postings = "\n\n".join(
            f'<job_posting number="{i}">\n{_posting_text(j, True)}\n</job_posting>' for i, j in enumerate(jobs, 1)
        )
    else:
        intro = "I'm applying for the job below and would like my CV tailored to it."
        reply = "Please reply with:"
        postings = f"<job_posting>\n{_posting_text(jobs[0], True)}\n</job_posting>"
    return f"""{intro} Please act as an expert CV writer and adapt my CV so it does better with recruiters and applicant tracking systems (ATS). In the rules below, "the candidate" means me.

{TAILOR_RULES}

{reply}
1. Fit: a score out of 100 for how well my real background meets the posting's requirements (not how polished the new CV is), and one or two sentences on why.
2. What matches: the main requirements I meet, each with brief evidence from my CV.
3. Gaps: the requirements my CV doesn't show.
4. What you changed and why, as a short list.
5. The complete tailored CV with clear headings (Summary, Skills, Experience, Education, ...) so I can paste it into Word. If you can create files, also give it to me as a Word (.docx) document.

<my_cv>
{cv_text}
</my_cv>

{postings}"""
