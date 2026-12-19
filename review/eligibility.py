"""§5 eligibility gate (document-level) - SPEC.md §5.2.

Detects source documents whose income the comparison logic was never built
to read - consolidated brokerage statements (INT+DIV+B in one PDF), Schedule
K-1s, 1099-OID - and excludes them before extraction. SPEC.md §5.2's own
reasoning: "the comparison shows a shortfall that is not an error" for these,
so the right move is to skip and say why, never to flag. Running Path A on an
excluded document also wastes real time/cost on it for nothing - consolidated
statements sampled 21 Sep run 6-21 pages vs 1-2 for standalone forms.

Detection is by the form titles printed on the pages (form_titles.py, pdfplumber text layer), not
by filename and not by any mention of a form in a sentence -
these documents are not reliably named in practice (see the Morgan Stanley
"MS_2025_1099-CONS_..." examples, which do name themselves, but nothing
guarantees that in general).

Not covered here - SPEC.md §5.2's other rows are properties of the RETURN,
not of a source document (Schedule E/F, Schedule C home office, 1099-S,
seller-financed mortgage interest with no 1099 at all): they need more
Drake-return parsing than drake.py currently does. See PARKING_LOT.md.
"""
import re
from pathlib import Path

import form_titles

# (reason, test on the form titles found and the page texts) - first match wins; the order only picks
# which reason is reported when a document (as consolidated statements do) matches more than one.
# Fix 5 (19 Dec 2026): decided from the form titles printed on the pages (form_titles.py), never from a
# mention - a 1099-INT whose instructions say "original issue discount ... Form 1099-OID" is eligible.
_INELIGIBLE = [
    ("consolidated 1099 (1099-B / broker proceeds present)",
     lambda forms, texts: "1099-B" in forms),
    ("consolidated statement (multiple 1099 sections in one document)",
     lambda forms, texts: any(form_titles.CONSOLIDATED_TITLE.search(t) for t in texts)),
    ("Schedule K-1", lambda forms, texts: "K-1" in forms),
    ("1099-OID (original issue discount)", lambda forms, texts: "1099-OID" in forms),
]


def classify(path: Path) -> str | None:
    """Reason string if the document is out of scope per SPEC.md §5.2's
    document-type rows, else None (eligible, or undeterminable here).

    A document with no text layer returns None rather than excluding it -
    image-only pages already get their own REVIEW/FAIL handling in the
    redaction gate; this function only acts on documents it can actually
    read, same principle as drake.py's blank-vs-not-found distinction: a
    miss is never treated as a positive result."""
    texts = form_titles.page_texts(path)
    if texts is None:
        return None  # let the existing unreadable-file handling deal with it
    if not "".join(texts).strip():
        return None
    forms = form_titles.forms_in_texts(texts)
    for reason, test in _INELIGIBLE:
        if test(forms, texts):
            return reason
    return None


def screen(paths) -> list:
    """[(path, reason|None)] for every document, in the order given - the one gate both run.py and
    check4_run.py call, once per run, with all their documents."""
    return [(path, classify(path)) for path in paths]
