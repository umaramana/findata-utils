"""
Check Extractor — core logic (no Streamlit).

Input is check pages taken from bank statement PDFs: a grid of 1-10 checks per page,
each with a printed "Check #... $..." line under it (or above it) as real PDF text.
Spec: docs/CARD-check-extractor-speed.md, Contract: features/check_extractor_speed.feature

Pipeline per page:
  load pages (image + PDF words) -> find check boxes (OpenCV)
  -> Tesseract reads each check's printed words: the "PAY TO THE ORDER OF" label and the check no.
  -> check no. and amount from the PDF text under or above each check (no OCR); the side is the one
     whose numbers match the check no. printed on the checks; a mismatch is flagged
  -> Surya reads only the strip right of the label, at the page's own scale, one call per page
  -> review rows -> Excel/CSV export.
No date, no memo. A page without PDF text is flagged, not OCR'd.
"""
import io
import re
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter, ImageOps

SUPPORTED_TYPES = ["pdf", "png", "jpg", "jpeg"]  # images have no PDF text: flagged, not read
PDF_DPI = 200
CONF_LEVELS = ["HIGH", "MEDIUM", "LOW"]


@dataclass
class OcrLine:
    text: str
    bbox: tuple          # (x0, y0, x1, y1) in pixels
    confidence: float = 0.0


@dataclass
class CheckImage:
    source: str          # original file name
    page: int            # 1-based page number within the file
    index: int           # 1-based check number within the page
    image: Image.Image = field(repr=False)


# ── Loading ───────────────────────────────────────────────────────────────────

def load_pages(file_name, data):
    """Return [(page_no, PIL.Image RGB, [OcrLine] PDF words in page pixels)] for a PDF or image.

    Images (and scanned PDF pages) have no PDF words: an empty list.
    """
    if file_name.lower().endswith(".pdf"):
        import pymupdf as fitz  # pip-only, no poppler needed
        pages = []
        with fitz.open(stream=data, filetype="pdf") as doc:
            zoom = PDF_DPI / 72
            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                words = [OcrLine(w[4], (w[0] * zoom, w[1] * zoom, w[2] * zoom, w[3] * zoom), 1.0)
                         for w in page.get_text("words") if w[4].strip()]
                pages.append((i, img, words))
        return pages
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")  # phone photos carry rotation in EXIF
    return [(1, img, [])]


# ── Segmentation ──────────────────────────────────────────────────────────────

MIN_ASPECT, MAX_ASPECT = 1.8, 3.4   # spec: ~2:1 to 3:1, with slack for skew/cropping
MIN_AREA_FRAC = 0.008  # a 24-check statement grid is ~2% per check; 17-up measured at ~3%
SIZE_BAND = (0.5, 2.0)  # keep boxes within this factor of the median check-shaped box


def segment_checks(page_img):
    """Split a page into check images; the whole page when no check box is found."""
    boxes = find_check_boxes(page_img)
    if not boxes:
        return [page_img]
    return [page_img.crop((x, y, x + w, y + h)) for x, y, w, h in boxes]


def find_check_boxes(page_img):
    """Check rectangles (x, y, w, h), row by row (top-to-bottom, then left-to-right)."""
    import cv2
    rgb = np.array(page_img)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 30, 120)
    edges = cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    page_h, page_w = gray.shape
    page_area = page_w * page_h
    boxes = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if h == 0 or w * h < MIN_AREA_FRAC * page_area or w * h > 0.98 * page_area:
            continue
        if MIN_ASPECT <= w / h <= MAX_ASPECT:
            boxes.append((x, y, w, h))

    boxes = _same_size_as_most(_drop_nested(boxes))
    boxes.sort(key=lambda b: (b[1] // max(b[3] // 2, 1), b[0]))  # row bands tolerate a few px of skew
    return boxes


def _same_size_as_most(boxes):
    """Checks on one page share a size; drop odd ones out (logos, header bars)."""
    if len(boxes) < 3:
        return boxes
    med = float(np.median([w * h for _, _, w, h in boxes]))
    lo, hi = SIZE_BAND
    return [b for b in boxes if lo * med <= b[2] * b[3] <= hi * med]


def _drop_nested(boxes):
    """Remove boxes mostly inside a larger box (e.g. the amount box inside a check)."""
    kept = []
    for b in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True):
        if not any(_overlap_frac(b, k) > 0.8 for k in kept):
            kept.append(b)
    return kept


def _overlap_frac(inner, outer):
    ix0, iy0 = max(inner[0], outer[0]), max(inner[1], outer[1])
    ix1 = min(inner[0] + inner[2], outer[0] + outer[2])
    iy1 = min(inner[1] + inner[3], outer[1] + outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    return (ix1 - ix0) * (iy1 - iy0) / float(inner[2] * inner[3])


# ── OCR engines (lazy-loaded) ─────────────────────────────────────────────────

class OcrEngineError(RuntimeError):
    pass


LABEL_SCALE = 3   # statement check images print the label ~10 px high: too small for Tesseract as is


def tesseract_label_finder(page_img):
    """Word boxes [OcrLine] in page pixels (Tesseract; printed text only).

    Each check is cut out, enlarged LABEL_SCALE x, contrast stretched and sharpened before reading:
    on real statements this found the label on 17/21 checks against 1/21 for the whole page (17 Dec).
    A page with no check box is read whole.
    """
    try:
        import pytesseract
        boxes = find_check_boxes(page_img) or [(0, 0, page_img.width, page_img.height)]
        out = []
        for x, y, w, h in boxes:
            crop = page_img.crop((x, y, x + w, y + h)).convert("L")
            crop = crop.resize((w * LABEL_SCALE, h * LABEL_SCALE), Image.LANCZOS)
            crop = ImageOps.autocontrast(crop, cutoff=1).filter(ImageFilter.SHARPEN)
            data = pytesseract.image_to_data(crop, config="--psm 11", output_type=pytesseract.Output.DICT)
            out += _tesseract_words(data, x, y, LABEL_SCALE)
        return out
    except (ImportError, OSError) as e:  # TesseractNotFoundError is an OSError
        raise OcrEngineError(f"Tesseract is not installed or not on PATH ({type(e).__name__}: {e})") from e


def _tesseract_words(data, ox, oy, scale):
    """image_to_data rows -> OcrLine word boxes mapped back to page pixels."""
    out = []
    for text, x, y, w, h, conf in zip(data["text"], data["left"], data["top"], data["width"],
                                      data["height"], data["conf"]):
        if text and text.strip():
            out.append(OcrLine(text.strip(), (ox + x / scale, oy + y / scale,
                                              ox + (x + w) / scale, oy + (y + h) / scale),
                               max(float(conf), 0) / 100))
    return out


class SuryaEngine:
    """Wraps Surya 0.17.x (pure torch). Models load once; first run downloads them."""

    def __init__(self):
        try:
            from surya.detection import DetectionPredictor
            from surya.foundation import FoundationPredictor
            from surya.recognition import RecognitionPredictor
        except ImportError as e:
            raise OcrEngineError(
                "Surya OCR is not installed. Run: pip install -r bookkeeping/requirements.txt"
            ) from e
        try:
            self._det = DetectionPredictor()
            self._rec = RecognitionPredictor(FoundationPredictor())
        except OSError as e:  # disk full / no network on first-run model download
            raise OcrEngineError(
                "Could not download or read the OCR models (first run needs internet and ~2 GB "
                f"free disk). ({type(e).__name__}: {e})"
            ) from e
        except (MemoryError, RuntimeError) as e:
            raise OcrEngineError(
                "Could not load the OCR models — likely not enough free RAM. "
                f"Close other apps and retry. ({type(e).__name__}: {e})"
            ) from e

    def ocr(self, img):
        """Return [OcrLine] for one image (full detection; used by diag_checks.py)."""
        result = self._rec([img], det_predictor=self._det, math_mode=False)[0]
        return [
            OcrLine(text=_strip_tags(ln.text), bbox=tuple(ln.bbox), confidence=float(ln.confidence or 0))
            for ln in result.text_lines
            if ln.text and ln.text.strip()
        ]

    def read_strips(self, images):
        """[(text, confidence)] for payee strips, one recognition call, no detection pass."""
        if not images:
            return []
        bboxes = [[[0, 0, im.width, im.height]] for im in images]
        results = self._rec(list(images), bboxes=bboxes, math_mode=False)
        out = []
        for res in results:
            lines = [ln for ln in res.text_lines if ln.text and ln.text.strip()]
            text = " ".join(_strip_tags(ln.text) for ln in lines)
            conf = min((float(ln.confidence or 0) for ln in lines), default=0.0)
            out.append((text, conf))
        return out


def _strip_tags(text):
    # Surya may wrap styled text in <b>/<i> etc.
    return re.sub(r"</?[a-z]+>", "", text).strip()


# ── Check pages from statement PDFs ─────────────────────────────────────────

# "Check"/"Chk"/"Ck" is required: the page header's "Account number: 1234" is not a check no.
CAPTION_NO_RE = re.compile(r"\b(?:check|chk|ck)\.?\s*(?:#|no\.?|number)?\s*:?\s*(\d{1,8})\b", re.I)
CAPTION_AMT_RE = re.compile(r"\$\s*(-?\d[\d,]*\.\d{2})\b")
LABEL_WORD_RE = re.compile(r"^(?:pay|to|the|order|of)+$", re.I)   # "ORDEROF" read as one word too
LABEL_ANCHOR_RE = re.compile(r"^(?:pay|order)", re.I)
PAYEE_PREFIX_RE = re.compile(
    r"^\s*(?:pay\s*to(?:\s*the)?(?:\s*order\s*of)?|(?:the\s*)?order\s*of)\b[\s:.\-]*", re.I)
FLAG_NO_TEXT = "no PDF text"
FLAG_NO_LABEL = "payee label not found"
FLAG_NO_DIFFERS = "check no. on the check reads {}, which is another check's line"
NUMBER_TOP = 0.4   # the printed check no. sits in the top part of the check (MICR at the bottom is left out)
STRIP_PAD_ABOVE = 1.0   # label heights above the label row: handwriting rises over the line
STRIP_PAD_BELOW = 0.3   # label heights below it


def extract_all(pages, label_finder, reader, clock=None):
    """All checks on all pages.

    pages: [(source, page_no, img, pdf_words)] (load_pages output with the file name in front).
    label_finder(page_img) -> [OcrLine] word boxes in page pixels (Tesseract).
    reader([strip images]) -> [(text, confidence)] (Surya), called once per page with strips.
    Returns ([(CheckImage, fields)], summary {pages, checks, strips, seconds}).
    """
    clock = clock or time.perf_counter
    start = clock()
    results, n_strips = [], 0
    for source, page_no, img, words in pages:
        boxes = find_check_boxes(img)
        if not boxes:
            continue
        if not words:
            side = "below"
            page_fields = [_printed_fields(words, boxes, i, side) for i in range(len(boxes))]
            for f in page_fields:
                f["flag"] = FLAG_NO_TEXT
        else:
            label_words = label_finder(img)
            printed_nos = [_printed_numbers(label_words, b) for b in boxes]
            side, page_fields = _pick_side(words, boxes, printed_nos)
            _flag_number_mismatch(page_fields, printed_nos)
            n_strips += _read_payees(img, boxes, page_fields, label_words, reader)
        for i, ((x, y, w, h), f) in enumerate(zip(boxes, page_fields), start=1):
            band = _caption_band(boxes, i - 1, side)
            top, bottom = (y - band, y + h) if side == "above" else (y, y + h + band)
            view = img.crop((x, max(int(top), 0), x + w, min(int(bottom), img.height)))
            results.append((CheckImage(source, page_no, i, view), f))
    summary = {"pages": len(pages), "checks": len(results), "strips": n_strips,
               "seconds": round(clock() - start, 1)}
    return results, summary


def run_summary_text(summary):
    """The one line shown after Extract All."""
    def n(k, word):
        return f"{summary[k]} {word}{'' if summary[k] == 1 else 's'}"
    per_page = summary["seconds"] / summary["pages"] if summary["pages"] else 0.0
    return (f"{n('pages', 'page')}, {n('checks', 'check')}, {n('strips', 'payee strip')} read "
            f"in {summary['seconds']:.1f} s ({per_page:.1f} s per page)")


def _pick_side(words, boxes, printed_nos):
    """('above' | 'below', page_fields): the side whose PDF lines belong to these checks.

    The side with more checks whose PDF check no. equals the number printed on the check wins;
    with no such evidence, the side where more checks have a PDF check no.; a tie stays below.
    """
    def score(fields):
        matches = sum(_norm_no(f["check_no"]) in nos for f, nos in zip(fields, printed_nos) if f["check_no"])
        return matches, sum(bool(f["check_no"]) for f in fields)
    below = [_printed_fields(words, boxes, i, "below") for i in range(len(boxes))]
    above = [_printed_fields(words, boxes, i, "above") for i in range(len(boxes))]
    return ("above", above) if score(above) > score(below) else ("below", below)


def _printed_numbers(label_words, box):
    """Digit-only words (3-8 digits) Tesseract read in the top part of box: the printed check no."""
    x, y, w, h = box
    out = set()
    for wd in label_words:
        cx, cy = (wd.bbox[0] + wd.bbox[2]) / 2, (wd.bbox[1] + wd.bbox[3]) / 2
        t = wd.text.strip().lstrip("#").strip()
        if x <= cx <= x + w and y <= cy <= y + NUMBER_TOP * h and t.isdigit() and 3 <= len(t) <= 8:
            out.add(_norm_no(t))
    return out


def _norm_no(no):
    return no.lstrip("0") or no


def _flag_number_mismatch(page_fields, printed_nos):
    """Flag a check whose printed number is another check's PDF check no. on the page: a pairing error.

    The PDF line comes from the bank, so a read number that matches no check is a misread: no flag.
    Values are never changed."""
    page_nos = {_norm_no(f["check_no"]) for f in page_fields if f["check_no"]}
    for f, nos in zip(page_fields, printed_nos):
        own = _norm_no(f["check_no"]) if f["check_no"] else None
        others = nos & (page_nos - {own})
        if own and nos and own not in nos and others:
            f["flag"] = FLAG_NO_DIFFERS.format(" / ".join(sorted(others)))


def _printed_fields(words, boxes, i, side="below"):
    """Check no. and amount from the PDF words in the gap under (or above) check i."""
    x, y, w, h = boxes[i]
    band = _caption_band(boxes, i, side)
    top, bottom = (y - band, y) if side == "above" else (y + h, y + h + band)
    caption = [wd for wd in words
               if x <= (wd.bbox[0] + wd.bbox[2]) / 2 <= x + w
               and top < (wd.bbox[1] + wd.bbox[3]) / 2 <= bottom]
    printed = _parse_caption(caption, side)
    return {
        "check_no": printed["check_no"],
        "amount": printed["amount"],
        "payee": "",
        "value_conf": 0.0,
        "flag": "",
        "raw_text": "[printed] " + " ".join(wd.text for wd in _reading_order(caption)),
    }


def _read_payees(img, boxes, page_fields, label_words, reader):
    """Find each check's label, read all strips in one call. Returns the number of strips read."""
    strips, owners = [], []
    for (x, y, w, h), f in zip(boxes, page_fields):
        sb = _strip_box(label_words, (x, y, w, h))
        if sb is None:
            f["flag"] = "; ".join(filter(None, [f["flag"], FLAG_NO_LABEL]))
            continue
        f["strip_box"] = sb
        strips.append(img.crop(sb))
        owners.append(f)
    if not strips:
        return 0
    for f, (text, conf) in zip(owners, reader(strips)):
        f["payee"] = _clean_payee(text)
        f["value_conf"] = round(float(conf), 3) if f["payee"] else 0.0
        f["raw_text"] += f"\n[strip] {text}"
    return len(strips)


def _strip_box(label_words, box):
    """(x0, y0, x1, y1) integer page pixels right of the payee label in box, or None."""
    x, y, w, h = box
    inside = [wd for wd in label_words
              if x <= (wd.bbox[0] + wd.bbox[2]) / 2 <= x + w and y <= (wd.bbox[1] + wd.bbox[3]) / 2 <= y + h
              and LABEL_WORD_RE.match(re.sub(r"[^A-Za-z]", "", wd.text))]
    anchors = [wd for wd in inside if LABEL_ANCHOR_RE.match(re.sub(r"[^A-Za-z]", "", wd.text))]
    if not anchors:
        return None
    a = min(anchors, key=lambda wd: (wd.bbox[1], wd.bbox[0]))   # "PAY" (top line) before "ORDER"
    lh = a.bbox[3] - a.bbox[1]
    label = [wd for wd in inside                                  # same line, or the next one down
             if a.bbox[1] - 0.5 * lh <= wd.bbox[1] <= a.bbox[3] + 1.5 * lh
             and wd.bbox[0] < x + 0.5 * w]
    lx1 = max(wd.bbox[2] for wd in label)
    ly0, ly1 = min(wd.bbox[1] for wd in label), max(wd.bbox[3] for wd in label)
    x0 = int(round(lx1)) + 2
    y0 = int(round(max(y, ly0 - STRIP_PAD_ABOVE * lh)))
    y1 = int(round(min(y + h, ly1 + STRIP_PAD_BELOW * lh)))
    x1 = int(x + w)
    if x1 - x0 < 10 or y1 - y0 < 5:
        return None
    return (x0, y0, x1, y1)


def _clean_payee(text):
    """Strip any label words read into the strip and the amount box at its right end."""
    for _ in range(2):  # "PAY TO THE" then a separate "ORDER OF"
        text = PAYEE_PREFIX_RE.sub("", text)
    text = re.sub(r"^[\s:.\-_]+|[\s_]+$", "", text)
    text = re.sub(r"\s*\$\s*[\d,]+(?:\.\d{2})?\s*$", "", text)  # amount box
    text = re.sub(r"\s*\$\s*$", "", text)  # lone "$" of the amount box
    return text.strip()


def _caption_band(boxes, i, side="below"):
    """Height of the gap below (or above) box i: up to the next box in its column, else half a check."""
    x, y, w, h = boxes[i]
    if side == "above":
        above = [b[1] + b[3] for b in boxes if b[1] + b[3] < y + h / 2 and abs(b[0] - x) < w / 2]
        return y - max(above) if above else min(0.5 * h, y)
    below = [b[1] for b in boxes if b[1] > y + h / 2 and abs(b[0] - x) < w / 2]
    return min(below) - (y + h) if below else 0.5 * h


def _reading_order(words):
    return sorted(words, key=lambda l: (l.bbox[1] // 20, l.bbox[0]))


def _caption_lines(caption):
    """Caption words grouped into text lines, top to bottom."""
    lines = {}
    for wd in _reading_order(caption):
        lines.setdefault(wd.bbox[1] // 20, []).append(wd.text)
    return [" ".join(ws) for _, ws in sorted(lines.items())]


def _parse_caption(caption, side="below"):
    """Check no. and amount from the caption line nearest the check (first below it, last above it)."""
    lines = _caption_lines(caption)
    if side == "above":
        lines = lines[::-1]
    no = next((m for m in map(CAPTION_NO_RE.search, lines) if m), None)
    amt = next((m for m in map(CAPTION_AMT_RE.search, lines) if m), None)
    return {
        "check_no": no.group(1) if no else "",
        "amount": float(amt.group(1).replace(",", "")) if amt else None,
    }


# ── Confidence ────────────────────────────────────────────────────────────────

def grade(fields):
    """Needs the printed check no. and amount; then the payee's read confidence decides."""
    if not fields.get("check_no") or fields.get("amount") is None or not fields.get("payee"):
        return "LOW"
    if fields["value_conf"] >= 0.85:
        return "HIGH"
    return "MEDIUM" if fields["value_conf"] >= 0.6 else "LOW"


def apply_payee_match(fields, matcher):
    """Phase 2: swap the OCR payee for the client's vendor (see payee_match.py).

    Keeps the OCR text in payee_ocr. An alias hit is a confirmed reading, so the
    payee counts as fully confident; a fuzzy match leaves grading unchanged.
    No match: Payee is left blank for the user to type, never filled with OCR text.
    """
    fields["payee_ocr"] = fields.get("payee", "")
    m = matcher.match(fields["payee_ocr"])
    fields["payee_match"] = m.kind
    fields["payee"] = m.vendor or ""
    if m.kind == "alias":
        fields["value_conf"] = 1.0
    return m


def flag_reason(fields, conf, ocr_failed=False):
    """Why a row needs a look, as text; '' when it doesn't."""
    if ocr_failed:
        return "OCR failed"
    if fields.get("flag"):
        return fields["flag"]
    reasons = []
    if not fields.get("check_no"):
        reasons.append("no check no.")
    if fields.get("amount") is None:
        reasons.append("no amount")
    if fields.get("payee_match") == "none":
        reasons.append("type payee")
    elif not fields.get("payee"):
        reasons.append("no payee read")
    elif conf == "LOW":
        reasons.append("payee unclear")
    return "; ".join(reasons)


def build_row(check, fields, ocr_failed=False):
    conf = "LOW" if ocr_failed else grade(fields)
    row = {
        "Source": check.source,
        "Page": check.page,
        "Check #": check.index,
        "Check No.": fields.get("check_no", ""),
        "Amount": fields.get("amount"),
        "Payee": "OCR FAILED" if ocr_failed else fields.get("payee", ""),
    }
    if "payee_ocr" in fields:  # payee matching ran (a client was picked)
        row["Payee (OCR)"] = fields["payee_ocr"]
    row.update({
        "Confidence": conf,
        "Flag": flag_reason(fields, conf, ocr_failed),
    })
    return row


# ── Export ────────────────────────────────────────────────────────────────────

EXPORT_COLS = ["Source", "Page", "Check #", "Check No.", "Amount",
               "Payee", "Payee (OCR)", "Confidence", "Flag"]
USD_FORMAT = '_("$"* #,##0.00_);_("$"* (#,##0.00);_("$"* "-"??_);_(@_)'  # same as stock_processor
CONF_FILLS = {"HIGH": "C6EFCE", "MEDIUM": "FFEB9C", "LOW": "FFC7CE"}


def to_excel(df):
    """Excel bytes: bold frozen header, filters, USD amounts, colour-coded confidence."""
    import pandas as pd
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    df = df[[c for c in EXPORT_COLS if c in df.columns]]
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Checks")
        ws = writer.sheets["Checks"]
        header_fill = PatternFill("solid", fgColor="1F4E79")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        cols = list(df.columns)
        for idx, name in enumerate(cols, start=1):
            letter = get_column_letter(idx)
            width = max([len(str(name))] + [len(str(v)) for v in df[name].tolist()]) + 2
            ws.column_dimensions[letter].width = min(max(width, 8), 45)
        if "Amount" in cols:
            col = cols.index("Amount") + 1
            for r in range(2, ws.max_row + 1):
                ws.cell(r, col).number_format = USD_FORMAT
        if "Confidence" in cols:
            col = cols.index("Confidence") + 1
            for r in range(2, ws.max_row + 1):
                cell = ws.cell(r, col)
                if cell.value in CONF_FILLS:
                    cell.fill = PatternFill("solid", fgColor=CONF_FILLS[cell.value])
    out.seek(0)
    return out.getvalue()
