"""Exports a structured CV to Word (.docx) and to a printable HTML page."""
from __future__ import annotations

import html
import io
import re

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ACCENT = RGBColor(0x1F, 0x3A, 0x5F)


def safe_filename(*parts: str) -> str:
    name = " - ".join(p for p in parts if p)
    name = re.sub(r"[^A-Za-z0-9 ._()-]+", "", name).strip() or "CV"
    return name[:120]


def _heading(doc, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text.upper())
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = ACCENT
    # bottom border under the heading
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in {"w:val": "single", "w:sz": "6", "w:space": "1", "w:color": "1F3A5F"}.items():
        bottom.set(qn(k), v)
    borders.append(bottom)
    p_pr.append(borders)


def _bullet(doc, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(1)
    p.add_run(text)


def _entry(doc, left_bold: str, left_rest: str, right: str, tab_pos) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.tab_stops.add_tab_stop(tab_pos, WD_TAB_ALIGNMENT.RIGHT)
    p.add_run(left_bold).bold = True
    if left_rest:
        p.add_run(f" — {left_rest}")
    if right:
        p.add_run(f"\t{right}")


def build_docx(cv: dict) -> bytes:
    doc = Document()
    section = doc.sections[0]
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Inches(0.75))
    section.top_margin = section.bottom_margin = Inches(0.6)
    tab_pos = section.page_width - section.left_margin - section.right_margin

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(2)

    p = doc.add_paragraph()
    run = p.add_run(cv.get("name") or "")
    run.bold = True
    run.font.size = Pt(20)
    run.font.color.rgb = ACCENT
    p.paragraph_format.space_after = Pt(0)
    if cv.get("headline"):
        p = doc.add_paragraph()
        r = p.add_run(cv["headline"])
        r.font.size = Pt(12)
        p.paragraph_format.space_after = Pt(0)
    if cv.get("contact"):
        p = doc.add_paragraph()
        r = p.add_run("  |  ".join(cv["contact"]))
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    if cv.get("summary"):
        _heading(doc, "Summary")
        doc.add_paragraph(cv["summary"])

    if cv.get("skills"):
        _heading(doc, "Skills")
        doc.add_paragraph("  •  ".join(cv["skills"]))

    if cv.get("experience"):
        _heading(doc, "Experience")
        for job in cv["experience"]:
            _entry(doc, job.get("title", ""), job.get("company", ""), job.get("dates", ""), tab_pos)
            if job.get("location"):
                loc = doc.add_paragraph()
                loc.paragraph_format.space_after = Pt(1)
                r = loc.add_run(job["location"])
                r.italic = True
                r.font.size = Pt(9.5)
            for b in job.get("bullets") or []:
                _bullet(doc, b)

    if cv.get("education"):
        _heading(doc, "Education")
        for ed in cv["education"]:
            _entry(doc, ed.get("degree", ""), ed.get("institution", ""), ed.get("dates", ""), tab_pos)
            for d in ed.get("details") or []:
                _bullet(doc, d)

    if cv.get("certifications"):
        _heading(doc, "Certifications")
        for c in cv["certifications"]:
            _bullet(doc, c)

    for extra in cv.get("extra_sections") or []:
        if extra.get("items"):
            _heading(doc, extra.get("heading") or "Other")
            for item in extra["items"]:
                _bullet(doc, item)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_html(cv: dict, title: str) -> str:
    e = html.escape
    out = [f"<h1>{e(cv.get('name') or '')}</h1>"]
    if cv.get("headline"):
        out.append(f"<div class='headline'>{e(cv['headline'])}</div>")
    if cv.get("contact"):
        out.append(f"<div class='contact'>{' &nbsp;|&nbsp; '.join(e(c) for c in cv['contact'])}</div>")
    if cv.get("summary"):
        out.append(f"<h2>Summary</h2><p>{e(cv['summary'])}</p>")
    if cv.get("skills"):
        out.append(f"<h2>Skills</h2><p>{' &nbsp;•&nbsp; '.join(e(s) for s in cv['skills'])}</p>")

    def entry(bold, rest, right, sub, bullets):
        head = f"<div class='entry'><span><b>{e(bold)}</b>{' — ' + e(rest) if rest else ''}</span><span>{e(right)}</span></div>"
        sub_html = f"<div class='sub'>{e(sub)}</div>" if sub else ""
        items = "".join(f"<li>{e(b)}</li>" for b in bullets)
        return head + sub_html + (f"<ul>{items}</ul>" if items else "")

    if cv.get("experience"):
        out.append("<h2>Experience</h2>")
        for j in cv["experience"]:
            out.append(entry(j.get("title", ""), j.get("company", ""), j.get("dates", ""), j.get("location", ""), j.get("bullets") or []))
    if cv.get("education"):
        out.append("<h2>Education</h2>")
        for ed in cv["education"]:
            out.append(entry(ed.get("degree", ""), ed.get("institution", ""), ed.get("dates", ""), ed.get("location", ""), ed.get("details") or []))
    if cv.get("certifications"):
        out.append("<h2>Certifications</h2><ul>" + "".join(f"<li>{e(c)}</li>" for c in cv["certifications"]) + "</ul>")
    for extra in cv.get("extra_sections") or []:
        if extra.get("items"):
            out.append(f"<h2>{e(extra.get('heading') or 'Other')}</h2><ul>" + "".join(f"<li>{e(i)}</li>" for i in extra["items"]) + "</ul>")

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(title)}</title>
<style>
  body {{ font-family: Calibri, 'Segoe UI', Arial, sans-serif; color: #222; max-width: 780px; margin: 32px auto; padding: 0 24px; font-size: 14px; line-height: 1.4; }}
  h1 {{ color: #1f3a5f; margin: 0; font-size: 28px; }}
  .headline {{ font-size: 16px; margin-top: 2px; }}
  .contact {{ color: #555; font-size: 13px; margin-top: 4px; }}
  h2 {{ color: #1f3a5f; font-size: 14px; text-transform: uppercase; letter-spacing: .04em; border-bottom: 1.5px solid #1f3a5f; padding-bottom: 2px; margin: 18px 0 6px; }}
  .entry {{ display: flex; justify-content: space-between; gap: 12px; margin-top: 8px; }}
  .entry span:last-child {{ white-space: nowrap; color: #444; }}
  .sub {{ font-style: italic; color: #555; font-size: 13px; }}
  ul {{ margin: 3px 0 0; padding-left: 20px; }} li {{ margin: 1px 0; }} p {{ margin: 4px 0; }}
  .bar {{ position: sticky; top: 0; background: #f3f5f8; border: 1px solid #dde3ea; padding: 8px 12px; border-radius: 8px; margin-bottom: 20px; font-family: 'Segoe UI', Arial, sans-serif; font-size: 13px; }}
  .bar button {{ margin-left: 8px; }}
  @media print {{ .bar {{ display: none; }} body {{ margin: 0 auto; }} }}
</style></head><body>
<div class="bar">Use your browser's print dialog and choose <b>Save as PDF</b> to get a PDF. <button onclick="window.print()">Print / Save as PDF</button></div>
{''.join(out)}
</body></html>"""
