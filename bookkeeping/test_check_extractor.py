"""
Synthetic tests for check_extractor (no real check images, no OCR needed): check-box
segmentation and the Excel export. Field reading is covered by the Contract,
test_contract_check_extractor_speed.py.
Run: python bookkeeping/test_check_extractor.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_extractor as ce  # noqa: E402


def test_segmentation():
    import numpy as np
    from PIL import Image, ImageDraw
    fails = 0
    # letter page at 100 dpi with 3 checks (6" x 2.75") stacked
    page = Image.new("RGB", (850, 1100), "white")
    d = ImageDraw.Draw(page)
    for top in (60, 400, 740):
        d.rectangle((125, top, 725, top + 275), outline="black", width=3)
        d.rectangle((600, top + 90, 710, top + 125), outline="black", width=2)  # amount box (nested)
        d.text((140, top + 100), "PAY TO THE ORDER OF", fill="black")
    crops = ce.segment_checks(page)
    if len(crops) != 3:
        fails += 1
        print(f"FAIL segmentation: expected 3 checks, got {len(crops)}")
    elif not all(1.8 < c.width / c.height < 3.4 for c in crops):
        fails += 1
        print("FAIL segmentation: crop aspect ratios", [c.size for c in crops])
    # statement grid, geometry from a real 17-check page (2550x3299 px, diag 06 Oct)
    xs, ys = (71, 881, 1691), (744, 1155, 1566, 1977, 2388, 2799)
    for n_checks, name in ((17, "17-up grid"), (18, "18-up grid")):
        page = Image.new("RGB", (2550, 3299), "white")
        d = ImageDraw.Draw(page)
        d.rectangle((2095, 438, 2419, 513), outline="black", width=3)  # header bar, not a check
        d.rectangle((60, 80, 460, 260), outline="black", width=3)      # check-shaped logo, ~0.3x a check
        cells = [(x, y) for y in ys for x in xs][:n_checks]
        for x, y in cells:
            d.rectangle((x, y + (x % 7), x + 750, y + 347 + (x % 7)), outline="black", width=3)  # slight skew
        crops = ce.segment_checks(page)
        if len(crops) != n_checks:
            fails += 1
            print(f"FAIL {name}: expected {n_checks}, got {len(crops)}")
    # row-major order: shade each cell by its index, read the shades back from the crops
    page = Image.new("RGB", (2550, 3299), "white")
    d = ImageDraw.Draw(page)
    for i, (x, y) in enumerate([(x, y) for y in ys for x in xs][:17]):
        d.rectangle((x, y + (x % 7), x + 750, y + 347 + (x % 7)), outline="black", width=3)
        d.rectangle((x + 300, y + 150, x + 450, y + 200), fill=(10 * i, 10 * i, 10 * i))
    got = [c.getpixel((c.width // 2, c.height // 2))[0] // 10 for c in ce.segment_checks(page)]
    if got != list(range(17)):
        fails += 1
        print(f"FAIL grid order: {got}")
    # 24-up (4x6) and 1-up pages
    for cols, rows_, name in ((4, 6, "24-up"), (1, 1, "1-up")):
        page = Image.new("RGB", (2550, 3299), "white")
        d = ImageDraw.Draw(page)
        cw, ch = (560, 250) if cols == 4 else (2200, 1000)
        for r in range(rows_):
            for c in range(cols):
                x, y = 60 + c * (cw + 50), 300 + r * (ch + 150)
                d.rectangle((x, y, x + cw, y + ch), outline="black", width=3)
        n = len(ce.segment_checks(page))
        if n != cols * rows_:
            fails += 1
            print(f"FAIL {name}: expected {cols * rows_}, got {n}")
    # blank page -> fallback to whole page
    blank = Image.new("RGB", (850, 1100), "white")
    if ce.segment_checks(blank)[0].size != blank.size:
        fails += 1
        print("FAIL segmentation fallback")
    # photo of a single check (no border): fallback keeps the whole image
    single = Image.fromarray(np.full((500, 1200, 3), 240, np.uint8))
    if len(ce.segment_checks(single)) != 1:
        fails += 1
        print("FAIL single check")
    return fails


def test_excel():
    import pandas as pd
    from openpyxl import load_workbook
    import io
    good = {"check_no": "1042", "amount": 1250.0, "payee": "ACME Plumbing LLC", "value_conf": 0.95}
    df = pd.DataFrame([
        ce.build_row(ce.CheckImage("a.pdf", 1, 1, None), good),
        ce.build_row(ce.CheckImage("a.pdf", 1, 2, None), {}, ocr_failed=True),
    ])
    ws = load_workbook(io.BytesIO(ce.to_excel(df)))["Checks"]
    fails = 0
    if ws.freeze_panes != "A2" or not ws.auto_filter.ref:
        fails += 1
        print("FAIL excel header/filter")
    if ws["E2"].value != 1250.0 or "$" not in ws["E2"].number_format:
        fails += 1
        print("FAIL excel amount", ws["E2"].value, ws["E2"].number_format)
    if ws["G2"].value != "HIGH" or ws["G3"].value != "LOW" or ws["G3"].fill.fgColor.rgb[-6:] != "FFC7CE" \
            or ws["F3"].value != "OCR FAILED" or ws["H3"].value != "OCR failed":
        fails += 1
        print("FAIL excel OCR-failed row")
    return fails


if __name__ == "__main__":
    total = test_segmentation() + test_excel()
    print("ALL PASS" if total == 0 else f"{total} FAILURE(S)")
    sys.exit(1 if total else 0)
