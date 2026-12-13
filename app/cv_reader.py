"""Turns an uploaded CV (PDF, Word, text) into plain text."""
from __future__ import annotations

import io
import re

from docx import Document
from pypdf import PdfReader

SUPPORTED = (".pdf", ".docx", ".txt", ".md")


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif name.endswith(".docx"):
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                cells = []
                for cell in row.cells:
                    if cell.text.strip() and cell.text not in cells:
                        cells.append(cell.text.strip())
                lines.append(" | ".join(cells))
        text = "\n".join(lines)
    elif name.endswith((".txt", ".md")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValueError(f"Unsupported file type. Use one of: {', '.join(SUPPORTED)}")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 50:
        raise ValueError("Couldn't read text from this file. If it's a scanned PDF, upload a Word or text version.")
    return text


def heuristic_skills(cv_text: str) -> list[str]:
    """Without AI: pull items from a 'Skills' section, if there is one."""
    m = re.search(r"(?im)^\s*(?:technical\s+|core\s+|key\s+)?skills[^\n]*\n(.{0,1500}?)(?:\n\s*\n[A-Z][A-Za-z ]{2,30}\n|\Z)",
                  cv_text, re.S)
    if not m:
        return []
    items = re.split(r"[,•·;|\n]|\s-\s", m.group(1))
    out = []
    for item in items:
        item = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9+#)]+$", "", item.split(":")[-1]).strip()
        if 1 < len(item) <= 40 and item.lower() not in {s.lower() for s in out}:
            out.append(item)
    return out[:40]
