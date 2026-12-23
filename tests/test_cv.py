"""Reading CVs."""
import io

import pytest
from docx import Document

from app.cv_reader import extract_text, heuristic_skills

CV_TEXT = """Jordan Rivera
Toronto, ON | jordan@example.com

SKILLS
SQL, Python, Excel, Power BI

EXPERIENCE
Data Analyst at Northwind Logistics, building dashboards for managers.
"""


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
