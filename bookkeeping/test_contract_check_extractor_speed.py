#!/usr/bin/env python3
"""
The Check Extractor speed Contract (features/check_extractor_speed.feature) run with pytest-bdd.

Each scenario builds a real one- or two-page PDF with PyMuPDF: empty check rectangles, and the
printed "Check #... $..." line under each check as real PDF text. The real code loads it
(ce.load_pages), finds the check boxes (OpenCV) and reads the PDF text. Only the two OCR engines
are fakes:
  label finder  FakeLabelFinder(page_img) -> [OcrLine] word boxes, in page pixels (stands in for Tesseract)
  reader        FakeReader([strip images]) -> [(text, confidence)], one per strip (stands in for Surya)
Names are invented (ACME, KLMN).

Interface the Contract pins (docs/CARD-check-extractor-speed.md):
  ce.load_pages(name, pdf_bytes)                -> [page tuple], passed on unchanged with the source name in front
  ce.extract_all(pages, label_finder, reader, clock=...) -> (results, summary)
      results: [(CheckImage, fields)]; fields["strip_box"] = (x0, y0, x1, y1) page pixels of the strip read
  ce.build_row(check, fields)                   -> the review-table row; "Flag" holds the reason text
  ce.run_summary_text(summary)                  -> the line shown after Extract All

Usage (Windows python, from bookkeeping):
  python.exe -m pytest test_contract_check_extractor_speed.py
"""
import pytest
import pymupdf as fitz
from pytest_bdd import given, parsers, scenarios, then, when

import check_extractor as ce

scenarios('features/check_extractor_speed.feature')

ZOOM = ce.PDF_DPI / 72
CHECK_W, CHECK_H = 252, 105          # points; 2.4:1 like a real check
COL_X, ROW_Y0, ROW_STEP = (36, 324), 60, CHECK_H + 45
LABEL = 'PAY TO THE ORDER OF'
TOL = 12                             # px: detected box edges vs the drawn rectangle


def q(name):
    return r'"(?P<{}>[^"]*)"'.format(name)


def nth(word):
    return int(word) - 1


# ── Page builder and fakes ──────────────────────────────────────────────────

def check_rect_px(i):
    """Drawn rectangle of check i (0-based), in page pixels: reading order, two per row."""
    x, y = COL_X[i % 2], ROW_Y0 + (i // 2) * ROW_STEP
    return (x * ZOOM, y * ZOOM, (x + CHECK_W) * ZOOM, (y + CHECK_H) * ZOOM)


def make_pdf(pages, sides=None, headers=None):
    """pages: [[caption text or None per check]]; sides: 'under' (default) or 'above' per page;
    headers: page-top text per page (e.g. the account number), or None."""
    doc = fitz.open()
    for captions, side, header in zip(pages, sides or ['under'] * len(pages), headers or [None] * len(pages)):
        page = doc.new_page(width=612, height=792)
        if header:
            page.insert_text((COL_X[0] + 6, ROW_Y0 - 26), header, fontsize=9)
        for i, cap in enumerate(captions):
            x, y = COL_X[i % 2], ROW_Y0 + (i // 2) * ROW_STEP
            page.draw_rect(fitz.Rect(x, y, x + CHECK_W, y + CHECK_H), color=(0, 0, 0), width=1.5)
            if cap:
                page.insert_text((x + 6, y - 8) if side == 'above' else (x + 6, y + CHECK_H + 14),
                                 cap, fontsize=9)
    data = doc.tobytes()
    doc.close()
    return data


def label_words(i, kind):
    """Word boxes of the payee label inside check i: 'one' line, or 'split' over two lines."""
    x0, y0, x1, y1 = check_rect_px(i)
    w, h = x1 - x0, y1 - y0
    cw, lh = 0.012 * w, 0.06 * h
    rows = [LABEL] if kind == 'one' else ['PAY TO THE', 'ORDER OF']
    out = []
    for r, text in enumerate(rows):
        top = y0 + 0.35 * h + r * 1.4 * lh
        x = x0 + 0.03 * w
        for word in text.split():
            out.append(ce.OcrLine(word, (x, top, x + cw * len(word), top + lh), 0.96))
            x += cw * (len(word) + 1)
    return out


def number_word(i, text):
    """The check number as Tesseract reads it, printed in the top right of check i."""
    x0, y0, x1, y1 = check_rect_px(i)
    w, h = x1 - x0, y1 - y0
    return ce.OcrLine(text, (x0 + 0.85 * w, y0 + 0.06 * h, x0 + 0.95 * w, y0 + 0.14 * h), 0.9)


class FakeLabelFinder:
    def __init__(self, per_page, numbers=None):
        self.per_page = per_page          # [{check index: 'one' | 'split' | None}]
        self.numbers = numbers or [{} for _ in per_page]   # [{check index: printed number}]
        self.page = 0

    def __call__(self, page_img):
        kinds, numbers = self.per_page[self.page], self.numbers[self.page]
        self.page += 1
        return ([w for i, k in sorted(kinds.items()) if k for w in label_words(i, k)]
                + [number_word(i, n) for i, n in sorted(numbers.items())])


class FakeReader:
    def __init__(self, texts):
        self.texts = texts                # queue of (text, conf), in the order strips are sent
        self.calls = []

    def __call__(self, images):
        self.calls.append(list(images))
        return [self.texts.pop(0) if self.texts else ('', 0.0) for _ in images]


# ── Givens ──────────────────────────────────────────────────────────────────

@pytest.fixture
def ctx():
    return {'pages': []}


def _add_page(ctx, n, text=True):
    ctx['pages'].append({
        'captions': [f'Check #{2001 + len(ctx["pages"]) * 10 + i} ${i + 1}0.00' if text else None
                     for i in range(n)],
        'labels': {i: 'one' for i in range(n)},
        'reads': {i: (f'ACME Vendor {i + 1}', 0.95) for i in range(n)},
        'side': 'under',
        'numbers': {},
        'header': None,
    })


def _page(ctx):
    return ctx['pages'][-1]


@given(parsers.re(r'a check page with (?P<n>\d+) checks?(?:, each with a payee label)?$'))
def _(ctx, n):
    _add_page(ctx, int(n))


@given(parsers.re(r'a check page with (?P<n>\d+) checks, PDF text (?P<side>under|above) each'))
def _(ctx, n, side):
    _add_page(ctx, int(n))
    _page(ctx)['side'] = side


@given('the PDF text for each check printed above it instead of under it')
def _(ctx):
    _page(ctx)['side'] = 'above'


def caption_no(cap):
    return cap.split()[1].lstrip('#')          # 'Check #2001 $10.00' -> '2001'


@given("the label finder reads each check's own number printed on the check")
def _(ctx):
    p = _page(ctx)
    p['numbers'] = {i: caption_no(c) for i, c in enumerate(p['captions'])}


@given(parsers.re(r'the label finder reads "(?P<read>\d+)" printed on check (?P<i>\d+), '
                  r'whose PDF line says (?P<no>\d+)'))
def _(ctx, read, i, no):
    p = _page(ctx)
    p['captions'][nth(i)] = f'Check #{no} $20.00'
    p['numbers'] = {j: caption_no(c) for j, c in enumerate(p['captions'])}
    p['numbers'][nth(i)] = read


@given(parsers.re(r"check (?P<i>\d+)'s PDF line says (?P<no>\d+)$"))
def _(ctx, i, no):
    p = _page(ctx)
    p['captions'][nth(i)] = f'Check #{no} $20.00'
    p['numbers'] = {j: caption_no(c) for j, c in enumerate(p['captions'])}


@given(parsers.re(r'the page header ' + q('header') + r" printed above check 1's line " + q('line')))
def _(ctx, header, line):
    _page(ctx)['header'] = header
    _page(ctx)['captions'][0] = line.replace('\\|', '|')


@given('the label finder reads no numbers on the checks')
def _(ctx):
    _page(ctx)['numbers'] = {}


@given(parsers.re(r'a scanned page with (?P<n>\d+) checks and no PDF text'))
def _(ctx, n):
    _add_page(ctx, int(n), text=False)


@given(parsers.re(r'2 check pages with 3 checks in all'))
def _(ctx):
    _add_page(ctx, 2)
    _add_page(ctx, 1)


@given(parsers.re(r'a check whose PDF text is ' + q('printed')))
def _(ctx, printed):
    _add_page(ctx, 1)
    _page(ctx)['captions'][0] = printed


@given(parsers.re(r'the PDF text ' + q('a') + r' under check (?P<i>\d+) and ' + q('b') + r' under check (?P<j>\d+)'))
def _(ctx, a, i, b, j):
    _page(ctx)['captions'][nth(i)] = a
    _page(ctx)['captions'][nth(j)] = b


@given(parsers.re(r'the PDF text ' + q('a') + r' under check (?P<i>\d+)$'))
def _(ctx, a, i):
    _page(ctx)['captions'][nth(i)] = a


@given(parsers.re(r'the (?:OCR|reader) reads ' + q('text') + r" (?:inside|from) check (?P<i>\d+)(?:'s strip)?"))
def _(ctx, text, i):
    _page(ctx)['reads'][nth(i)] = (text, 0.95)


@given(parsers.re(r'its payee ' + q('payee') + r' read at (?P<conf>[\d.]+) confidence'))
def _(ctx, payee, conf):
    _page(ctx)['reads'][0] = (payee, float(conf))


@given(parsers.re(r'the label finder sees "PAY TO THE ORDER OF" in check 1 and in check 2'))
def _(ctx):
    _page(ctx)['labels'].update({0: 'one', 1: 'one'})


@given(parsers.re(r'the label finder sees "PAY TO THE" above "ORDER OF" in check (?P<i>\d+)'))
def _(ctx, i):
    _page(ctx)['labels'][nth(i)] = 'split'


@given(parsers.re(r'the label finder sees no payee label in check (?P<i>\d+)'))
def _(ctx, i):
    _page(ctx)['labels'][nth(i)] = None


# ── When ────────────────────────────────────────────────────────────────────

class FakeClock:
    """0 s at the first call, 10 s at every later call: a run takes 10 s."""
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return 0.0 if self.n == 1 else 10.0


@when(parsers.re(r'the page is extracted|all pages are extracted|it is graded'))
def _(ctx):
    pdf = make_pdf([p['captions'] for p in ctx['pages']], [p['side'] for p in ctx['pages']],
                   [p['header'] for p in ctx['pages']])
    pages = [('statement.pdf',) + tuple(p) for p in ce.load_pages('statement.pdf', pdf)]
    # strips go to the reader in check order, labelled checks only
    texts = [p['reads'][i] for p in ctx['pages'] for i in sorted(p['labels']) if p['labels'][i]]
    ctx['finder'] = FakeLabelFinder([p['labels'] for p in ctx['pages']],
                                    [p['numbers'] for p in ctx['pages']])
    ctx['reader'] = FakeReader(texts)
    ctx['results'], ctx['summary'] = ce.extract_all(pages, label_finder=ctx['finder'],
                                                    reader=ctx['reader'], clock=FakeClock())
    ctx['rows'] = [ce.build_row(chk, f) for chk, f in ctx['results']]


def _row(ctx, i):
    rows = ctx['rows']
    assert len(rows) > nth(i), f'only {len(rows)} check(s) extracted'
    return rows[nth(i)]


def _strips(ctx):
    return [img for call in ctx['reader'].calls for img in call]


# ── Thens ───────────────────────────────────────────────────────────────────

@then(parsers.re(r'check (?P<i>\d+) has check no\. ' + q('no') + r', amount (?P<amt>[\d.]+) and payee '
                 + q('payee')))
def _(ctx, i, no, amt, payee):
    row = _row(ctx, i)
    assert (row['Check No.'], row['Amount'], row['Payee']) == (no, float(amt), payee), row


@then(parsers.re(r'checks 1 to (?P<n>\d+) have their own check no\. and amount'))
def _(ctx, n):
    assert len(ctx['rows']) == int(n), ctx['rows']
    for row, cap in zip(ctx['rows'], _page(ctx)['captions']):
        _, no, amt = cap.split()
        assert (row['Check No.'], row['Amount']) == (no.lstrip('#'), float(amt.lstrip('$'))), (cap, row)


@then("each check's review picture includes the line above it")
def _(ctx):
    import numpy as np
    for i, (chk, _) in enumerate(ctx['results']):
        x0, y0, x1, y1 = check_rect_px(i)
        extra = chk.image.height - (y1 - y0)       # rows of the picture above the check itself
        assert extra > 20, (i, chk.image.size)
        top = np.asarray(chk.image.convert('L'))[: int(extra) - 8]
        assert (top < 128).any(), f'no printed line in the top {extra:.0f} px of check {i + 1}'


@then(parsers.re(r'check (?P<i>\d+) keeps check no\. ' + q('no') + ' from the PDF line'))
def _(ctx, i, no):
    assert _row(ctx, i)['Check No.'] == no


@then(parsers.re(r'check (?P<i>\d+) is flagged ' + q('flag') + '$'))
def _(ctx, i, flag):
    assert flag in str(_row(ctx, i)['Flag']), _row(ctx, i)


@then(parsers.re(r'check (?P<i>\d+) has no check-number flag'))
def _(ctx, i):
    assert 'check no. on the check' not in str(_row(ctx, i)['Flag']), _row(ctx, i)


@then(parsers.re(r'check (?P<i>\d+) has amount (?P<amt>[\d.]+)$'))
def _(ctx, i, amt):
    assert _row(ctx, i)['Amount'] == float(amt)


@then(parsers.re(r'check (?P<i>\d+) has payee ' + q('payee')))
def _(ctx, i, payee):
    assert _row(ctx, i)['Payee'] == payee


@then(parsers.re(r'every check on it is LOW and flagged ' + q('flag')))
def _(ctx, flag):
    assert len(ctx['rows']) == len(_page(ctx)['captions'])
    for row in ctx['rows']:
        assert row['Confidence'] == 'LOW' and flag in str(row['Flag']), row


@then(parsers.re(r'check (?P<i>\d+) is LOW and flagged ' + q('flag')))
def _(ctx, i, flag):
    row = _row(ctx, i)
    assert row['Confidence'] == 'LOW' and flag in str(row['Flag']), row


@then('nothing is sent to recognition')
def _(ctx):
    assert _strips(ctx) == []


@then('the reader gets one strip per check')
def _(ctx):
    assert len(_strips(ctx)) == len(_page(ctx)['captions'])


@then("each strip starts right of its label, spans the label's row and runs to the check's right edge")
def _(ctx):
    assert ctx['results']
    for i, (_, f) in enumerate(ctx['results']):
        words = label_words(i, 'one')
        lx1 = max(w.bbox[2] for w in words)
        ly0, ly1 = min(w.bbox[1] for w in words), max(w.bbox[3] for w in words)
        cx0, cy0, cx1, cy1 = check_rect_px(i)
        x0, y0, x1, y1 = f['strip_box']
        assert lx1 <= x0 <= lx1 + 0.05 * (cx1 - cx0), (i, f['strip_box'])
        assert cy0 - TOL <= y0 <= ly0 and ly1 <= y1 <= cy1 + TOL, (i, f['strip_box'])
        assert abs(x1 - cx1) <= TOL, (i, f['strip_box'])


@then("each strip is at the page's own scale, not enlarged")
def _(ctx):
    strips = _strips(ctx)
    assert len(strips) == len(ctx['results'])
    for img, (_, f) in zip(strips, ctx['results']):
        x0, y0, x1, y1 = f['strip_box']
        assert img.size == (round(x1 - x0), round(y1 - y0)), (img.size, f['strip_box'])


@then(parsers.re(r'the reader is called once, with (?P<n>\d+) strips'))
def _(ctx, n):
    assert [len(c) for c in ctx['reader'].calls] == [int(n)]


@then(parsers.re(r"check (?P<i>\d+)'s strip starts right of the wider of the two, and spans both lines"))
def _(ctx, i):
    words = label_words(nth(i), 'split')
    x0, y0, x1, y1 = ctx['results'][nth(i)][1]['strip_box']
    assert x0 >= max(w.bbox[2] for w in words)
    assert y0 <= min(w.bbox[1] for w in words) and y1 >= max(w.bbox[3] for w in words)


@then(parsers.re(r'no strip from check (?P<i>\d+) is sent to the reader'))
def _(ctx, i):
    assert not ctx['results'][nth(i)][1].get('strip_box')
    labelled = sum(1 for k in _page(ctx)['labels'].values() if k)
    assert len(_strips(ctx)) == labelled


@then(parsers.re(r'the table columns are (?P<cols>.+)'))
def _(ctx, cols):
    expected = [c.strip() for c in cols.replace(' and ', ', ').split(',')]
    assert ctx['rows']
    for row in ctx['rows']:
        assert list(row) == expected, list(row)


@then(parsers.re(r'its confidence is (?P<grade>HIGH|MEDIUM|LOW)'))
def _(ctx, grade):
    assert _row(ctx, '1')['Confidence'] == grade


@then('the run summary shows 2 pages, 3 checks, the number of strips read and seconds per page')
def _(ctx):
    s = ctx['summary']
    assert (s.get('pages'), s.get('checks'), s.get('strips'), s.get('seconds')) == (2, 3, 3, 10.0), s
    text = ce.run_summary_text(s)
    for part in ('2 pages', '3 checks', '3 payee strips', '5.0 s per page'):
        assert part in text, text


# ── Real Tesseract on a made-up statement page ──────────────────────────────

FONTS = r'C:\Windows\Fonts'
STATEMENT_PAYEES = ['ACME Roofing', 'KLMN Supply', 'Zeta Lumber', 'Bolt Electric',
                    'Quill Paint', 'Rivet Steel', 'Nova Glass', 'Pike Hauling']


@given(parsers.re(r'a made-up statement page with (?P<n>\d+) checks about (?P<w>\d+) px wide'))
def _(ctx, n, w):
    ctx['stmt'] = {'n': int(n), 'w': int(w)}


@given(parsers.re(r'the "PAY TO THE ORDER OF" label printed about (?P<px>\d+) px high'))
def _(ctx, px):
    from PIL import Image, ImageDraw, ImageFont
    n, cw, px = ctx['stmt']['n'], ctx['stmt']['w'], int(px)
    ch = int(cw / 2.33)
    img = Image.new('RGB', (1700, 2200), 'white')
    d = ImageDraw.Draw(img)
    printed = ImageFont.truetype(FONTS + r'\arial.ttf', px)
    hand = ImageFont.truetype(FONTS + r'\segoesc.ttf', int(px * 2.2))
    for i in range(n):
        r, c = divmod(i, 2)
        x, y = 120 + c * (cw + 60), 150 + r * (ch + 180)
        d.rectangle((x, y, x + cw, y + ch), outline='black', width=2)
        d.text((x + 15, y + 15), 'ACME HOLDINGS LLC  123 MAIN ST', font=printed, fill='black')
        d.text((x + cw - 120, y + 15), str(1043 + i), font=printed, fill='black')
        ly = y + int(ch * 0.42)
        d.text((x + 15, ly), LABEL, font=printed, fill='black')
        lx = x + 15 + d.textlength(LABEL, font=printed)
        d.line((lx + 5, ly + px + 2, x + cw - 150, ly + px + 2), fill='black')
        d.text((lx + 25, ly - int(px * 1.6)), STATEMENT_PAYEES[i % 8], font=hand, fill=(20, 20, 120))
        d.rectangle((x + cw - 135, ly - 8, x + cw - 15, ly + px + 6), outline='black')
        d.text((x + 15, y + ch - 40), 'MEMO', font=printed, fill='black')
    ctx['stmt']['img'] = img


@when('the Tesseract label finder looks at the page')
def _(ctx):
    img = ctx['stmt']['img']
    ctx['stmt']['boxes'] = ce.find_check_boxes(img)
    ctx['stmt']['words'] = ce.tesseract_label_finder(img)


@then(parsers.re(r'the label is found on all (?P<n>\d+) checks'))
def _(ctx, n):
    boxes = ctx['stmt']['boxes']
    assert len(boxes) == int(n), f'{len(boxes)} check boxes found'
    found = [ce._strip_box(ctx['stmt']['words'], b) is not None for b in boxes]
    assert all(found), f'label found on {sum(found)}/{len(boxes)} checks: {found}'
