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

Item 2b (Contract features/run/04_split_by_ein.feature): plan() also says how to split a file
whose W-2 pages show different EINs, one page list per EIN. run.py does the split, local mode only.
"""
import re
from pathlib import Path

import pdfplumber

NOT_HANDLED = "multiple documents in one file - not handled"

_EIN_LABEL = re.compile(r"employer identification number", re.I)
_EIN = re.compile(r"employer identification number.{0,80}?\b(\d{2}-\d{7})\b", re.I | re.S)
_BOX_1 = re.compile(r"wages, tips, other compensation.{0,80}?\$?\s*([\d,]+\.\d{2})\b", re.I | re.S)
_STATE = re.compile(r"\b15\s+state\s+([A-Z]{2})\b.{0,80}?([\d,]+\.\d{2})\b", re.I | re.S)


def _page_texts(pdf_path: Path) -> list[str]:
    with pdfplumber.open(pdf_path) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


def w2_pages(page_texts: list[str]) -> list[tuple]:
    """(page index, EIN or None, box 1 or None, state row or None) for each W-2 page, in page order.
    The state row is box 15 (state) with the first amount after it; read for 2b (per-state copies)."""
    out = []
    for i, text in enumerate(page_texts):
        if "W-2" not in text or not _EIN_LABEL.search(text):
            continue
        ein, box1, state = _EIN.search(text), _BOX_1.search(text), _STATE.search(text)
        out.append((i, ein.group(1) if ein else None,
                    box1.group(1).replace(",", "") if box1 else None,
                    (state.group(1).upper(), state.group(2).replace(",", "")) if state else None))
    return out


def plan(pdf_path: Path):
    """None = nothing to do (fewer than two W-2 pages, or every W-2 page is a copy of one W-2).
    NOT_HANDLED = an EIN or box 1 not readable, or one EIN with different box 1 or state rows.
    Otherwise a list of 0-based page lists, one per EIN in first-seen order (item 2b: split).
    A file that will not open is left to extraction (it reports UNREAD)."""
    try:
        pages = w2_pages(_page_texts(Path(pdf_path)))
    except Exception:
        return None
    if len(pages) < 2:
        return None
    if any(ein is None or box1 is None for _i, ein, box1, _s in pages):
        return NOT_HANDLED
    groups = {}
    for i, ein, box1, state in pages:
        groups.setdefault(ein, []).append((i, box1, state))
    if any(len({(b, s) for _i, b, s in rows}) > 1 for rows in groups.values()):
        return NOT_HANDLED
    if len(groups) == 1:
        return None
    return [[i for i, _b, _s in rows] for rows in groups.values()]


_INSTRUCTION_WORDING = re.compile(r"notice to employee|instructions for employee", re.I)
_ANY_EIN = re.compile(r"\b\d{2}-\d{7}\b")
_ANY_AMOUNT = re.compile(r"\d\.\d{2}\b")
_OTHER_FORM = re.compile(r"\b(?:1099|1098|1095|5498|1042-S)|\bW-2G\b|\bK-1\b", re.I)


def instruction_pages(pdf_path: Path, pages: list[int]) -> set[int]:
    """Of the 0-based pages given (pages of a split file in no EIN group), those that are W-2
    instructions (run Contract 04): "Notice to Employee" or "Instructions for Employee" wording,
    no EIN, no amount with cents, and no other form named. The rest are UNREAD (could feed any line)."""
    texts = _page_texts(Path(pdf_path))
    return {p for p in pages
            if _INSTRUCTION_WORDING.search(texts[p]) and not _ANY_EIN.search(texts[p])
            and not _ANY_AMOUNT.search(texts[p]) and not _OTHER_FORM.search(texts[p])}


def check(pdf_path: Path) -> str | None:
    """NOT_HANDLED when the file's W-2 pages are not all copies of one W-2, else None.
    A file that can be split by EIN is still NOT_HANDLED here; run.py splits it in local mode only."""
    return None if plan(pdf_path) is None else NOT_HANDLED
