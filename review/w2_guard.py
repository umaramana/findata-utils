"""W-2 guard (check 4 v0.1, item 2a; Contract features/run/03_several_w2_guard.feature).

Copy-page dedup (page_filter.py) drops every copy page after the first. That is right for
Copy B / C / 2 of one W-2 and wrong when one file holds two different W-2s. Before dedup,
this reads the EIN and box 1 from each W-2 page's text layer on this machine (deterministic,
no model, nothing sent). Same EIN and same box 1 on every W-2 page = copies, left to dedup
as today. Anything else = more than one W-2 in the file: not handled, the file is skipped
and the lines it feeds are INCOMPLETE.

A "W-2 page" is a page whose text layer shows "W-2" and "Employer identification number".
Pages with no text layer are not W-2 pages here (extraction lists them as UNREAD).
Reading the EIN and box 1 from text depends on the layout (PARKING_LOT.md).
"""
import re
from pathlib import Path

import pdfplumber

NOT_HANDLED = "multiple documents in one file - not handled"

_EIN_LABEL = re.compile(r"employer identification number", re.I)
_EIN = re.compile(r"employer identification number.{0,80}?\b(\d{2}-\d{7})\b", re.I | re.S)
_BOX_1 = re.compile(r"wages, tips, other compensation.{0,80}?\$?\s*([\d,]+\.\d{2})\b", re.I | re.S)


def _page_texts(pdf_path: Path) -> list[str]:
    with pdfplumber.open(pdf_path) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


def w2_pages(page_texts: list[str]) -> list[tuple]:
    """(EIN or None, box 1 or None) for each W-2 page, in page order."""
    out = []
    for text in page_texts:
        if "W-2" not in text or not _EIN_LABEL.search(text):
            continue
        ein, box1 = _EIN.search(text), _BOX_1.search(text)
        out.append((ein.group(1) if ein else None,
                    box1.group(1).replace(",", "") if box1 else None))
    return out


def check(pdf_path: Path) -> str | None:
    """NOT_HANDLED when the file's W-2 pages are not all copies of one W-2, else None.
    A file that will not open is left to extraction (it reports UNREAD)."""
    try:
        pages = w2_pages(_page_texts(Path(pdf_path)))
    except Exception:
        return None
    if len(pages) < 2:
        return None
    if len(set(pages)) == 1 and None not in pages[0]:
        return None
    return NOT_HANDLED
