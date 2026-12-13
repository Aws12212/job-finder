"""Reading CVs, exporting tailored CVs, and the Copy for Claude message."""
import io

import pytest
from docx import Document

from app.ai import chat_prompt
from app.cv_export import build_docx, build_html, safe_filename
from app.cv_reader import extract_text, heuristic_skills

CV_TEXT = """Jordan Rivera
Toronto, ON | jordan@example.com

SKILLS
SQL, Python, Excel, Power BI

EXPERIENCE
Data Analyst at Northwind Logistics, building dashboards for managers.
"""

CV = {
    "name": "Jordan <Rivera>", "headline": "Data Analyst", "contact": ["Toronto, ON"], "summary": "Analyst.",
    "skills": ["SQL", "Python"],
    "experience": [{"title": "Data Analyst", "company": "Northwind", "location": "Toronto", "dates": "2023 – now",
                    "bullets": ["Built dashboards"]}],
    "education": [{"degree": "BSc Statistics", "institution": "U of T", "location": "", "dates": "2021", "details": []}],
    "certifications": [], "extra_sections": [{"heading": "Languages", "items": ["English", "French"]}],
}


def test_reads_text_and_word_files():
    assert "Northwind" in extract_text("cv.txt", CV_TEXT.encode())
    doc = Document()
    for line in CV_TEXT.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    assert "Power BI" in extract_text("cv.docx", buf.getvalue())


def test_rejects_unsupported_or_empty_files():
    with pytest.raises(ValueError, match="Unsupported"):
        extract_text("cv.odt", b"whatever")
    with pytest.raises(ValueError, match="Couldn't read"):
        extract_text("cv.txt", b"too short")


def test_skills_from_a_skills_section():
    assert heuristic_skills(CV_TEXT)[:4] == ["SQL", "Python", "Excel", "Power BI"]


def test_word_export_is_a_valid_document():
    data = build_docx(CV)
    assert data[:2] == b"PK"  # .docx files are zip archives
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    assert "Built dashboards" in text and "LANGUAGES" in text


def test_printable_view_escapes_text():
    html = build_html(CV, "title")
    assert "Jordan &lt;Rivera&gt;" in html
    assert "<Rivera>" not in html


def test_safe_filename():
    assert safe_filename("Jordan", "Acme/Inc", "Data Analyst?") == "Jordan - AcmeInc - Data Analyst"


def test_copy_for_claude_message_has_cv_posting_and_rules():
    jobs = [{"title": "Data Analyst", "company": "Acme", "location": "Ottawa", "url": "https://example.com/1",
             "description": "SQL needed"}]
    message = chat_prompt(CV_TEXT, jobs)
    assert "<my_cv>" in message and "Northwind" in message
    assert "Job title: Data Analyst" in message and "Link: https://example.com/1" in message
    assert "Never invent employers" in message


def test_copy_for_claude_message_numbers_several_jobs():
    jobs = [{"title": t, "company": "Acme", "location": "", "description": ""} for t in ("A", "B")]
    message = chat_prompt(CV_TEXT, jobs)
    assert '<job_posting number="1">' in message and '<job_posting number="2">' in message
    assert "For each job, in order" in message
