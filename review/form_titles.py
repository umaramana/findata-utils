"""Form titles on each page (fix 4, combined-file guard; Contract features/run/07_combined_file_guard.feature).

Reads each page's text layer on this machine (pdfplumber, no model, nothing sent) and finds the
form titles printed on it. A form title = the form number and its printed name close together:
"Form 1099-INT Interest Income", "W-2 Wage and Tax Statement". The number may sit before or after
the name, at most 60 characters and one line break apart. The name must be in Title Case or
CAPITALS, so a lower-case box label ("1 Interest income") or a sentence in the instructions
("report any original issue discount ...") is not a title.

W-2 instruction pages ("Notice to Employee" / "Instructions for Employee" with no EIN and no amount
with cents) are not read. Copy pages of one form show the same title, so they count once.
A file with more than one form type is a combined file: run.py does not extract it.
Titles are matched to the printed IRS names; a substitute statement that prints a different
name is not recognised (PARKING_LOT.md).
"""
import re
from pathlib import Path

import pdfplumber

import w2_guard

COMBINED = "combined file - not handled"

_GAP = 60  # most characters between the form number and its name

# form id -> (number pattern, case-insensitive; printed names, Title Case - CAPITALS also accepted)
_FORMS = {
    "W-2": (r"\bW-2(?![\dG])", ["Wage and Tax Statement"]),
    "1099-INT": (r"\b1099-INT\b", ["Interest Income"]),
    "1099-DIV": (r"\b1099-DIV\b", ["Dividends and Distributions"]),
    "1099-B": (r"\b1099-B\b", ["Proceeds From Broker", "Proceeds from Broker"]),
    "1099-R": (r"\b1099-R\b", ["Distributions From Pensions", "Distributions from Pensions"]),
    "1099-NEC": (r"\b1099-NEC\b", ["Nonemployee Compensation"]),
    "1099-MISC": (r"\b1099-MISC\b", ["Miscellaneous Information", "Miscellaneous Income"]),
    "1098": (r"(?<![-\w])1098(?![-\w])", ["Mortgage Interest Statement"]),
    "1098-T": (r"\b1098-T\b", ["Tuition Statement"]),
    "K-1": (r"\bSchedule K-1\b", ["Partner's Share of Income", "Shareholder's Share of Income",
                                  "Beneficiary's Share of Income"]),
    "SSA-1099": (r"\bSSA-1099\b", ["Social Security Benefit Statement"]),
}


def _name_pattern(names: list[str]) -> re.Pattern:
    variants = []
    for n in names:
        for v in (n, n.upper()):
            variants.append(re.escape(v).replace("'", "['\u2019]").replace(r"\ ", r"\s+"))
    return re.compile("|".join(variants))


_COMPILED = {f: (re.compile(num, re.I), _name_pattern(names)) for f, (num, names) in _FORMS.items()}


def _near(text: str, a: int, b: int) -> bool:
    """True when the text between offsets a and b is short and has at most one line break."""
    gap = text[a:b]
    return len(gap) <= _GAP and gap.count("\n") <= 1


def forms_on_page(text: str) -> set[str]:
    """Form ids whose title is printed on this page's text."""
    found = set()
    for form, (number, name) in _COMPILED.items():
        names = list(name.finditer(text))
        for m in number.finditer(text):
            if any(_near(text, m.end(), n.start()) if n.start() >= m.end() else _near(text, n.end(), m.start())
                   for n in names):
                found.add(form)
                break
    return found


def _is_w2_instructions(text: str) -> bool:
    return bool(w2_guard._INSTRUCTION_WORDING.search(text)) and not w2_guard._ANY_EIN.search(text) \
        and not w2_guard._ANY_AMOUNT.search(text) and not w2_guard._OTHER_FORM.search(text)


def forms_in_file(pdf_path: Path) -> set[str] | None:
    """Form ids titled anywhere in the file, W-2 instruction pages left out; None if it cannot be opened."""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            texts = [page.extract_text() or "" for page in pdf.pages]
    except Exception:
        return None
    found = set()
    for text in texts:
        if not _is_w2_instructions(text):
            found |= forms_on_page(text)
    return found


def combined(pdf_path: Path) -> list[str] | None:
    """The form types found, sorted, when the file holds more than one; else None."""
    forms = forms_in_file(pdf_path)
    return sorted(forms) if forms and len(forms) > 1 else None
