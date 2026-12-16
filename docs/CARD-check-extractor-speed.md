# Card: Check Extractor speed

Status: DRAFT (15 Dec 2026). Uma to pick which items to build. Repo: `findata-utils`.
Code: `bookkeeping/check_extractor.py` (engine and fields), `stock_processor/check_extractor_page.py` (page).

## Why it is slow (from reading the code; not measured yet)
Surya is not installed on the WSL box, so nothing here has been timed. These are the likely causes,
biggest first.

| # | Cause | Where |
|---|---|---|
| 1 | **Surya runs on CPU.** Text recognition is a transformer model. With no GPU, every text line costs real time. | `SuryaEngine` |
| 2 | **Statement pages read every line on the page.** With "Multiple checks per page" on, the whole 200 DPI page goes through recognition: bank header, footer, the printed bank name and address on each check, the written-out "dollars" line and MICR. Only the payee row inside each check and the printed caption under it are used. A 17-check page is roughly 150+ lines, and most of the time goes on lines that are thrown away. | `_run_extraction` → `engine.ocr(img)` on the full page |
| 3 | **One image per Surya call.** `self._rec([img], ...)` is called once per page or per check, so Surya never batches. In single-check mode every crop is a separate call. | `SuryaEngine.ocr` |
| 4 | **The page slows down after extraction too.** Every click reruns the Streamlit script. Each rerun sends up to 24 full-size page images (about 1700×2200 each) as thumbnails, and builds the Excel file again for the download button. This makes editing the review table sluggish. It does not affect OCR time. | `_render_upload`, `_render_export` |
| 5 | **Model load after each Streamlit restart.** It's cached with `st.cache_resource`, but every restart reloads about 1–2 GB of models. | `_get_engine` |

## Confirmed 15 Dec: the PDF's own text is never used
A real run took about 2 hours for 20 pages (11 files, 1–10 checks per page), so about 6 minutes per page.
Uma: check no. and amount are already in the PDF as text, so OCR is only needed for the payee (and date).
The code does not do this. `load_pages` turns every PDF page into a 200 DPI picture, and the whole picture
goes through OCR, including the printed `Check# / date / $amount` line under each check. Nothing reads
the PDF's text layer (no `get_text` anywhere). The amount box inside the check is also OCR'd,
because `_payee_from_amount_row` uses it to find the payee row.

## Build items (pick some, one at a time)
- **E. Use the PDF text layer for the printed line (new, top priority with B).** For PDF pages, read
  the words and their positions with PyMuPDF (`page.get_text("words")`), scale them to the 200 DPI
  picture, and use the words in each caption band for check no., date and amount, through the same
  `_parse_caption`. OCR is then needed only inside the check boxes. If a page has no text layer
  (a scan or a photo), fall back to today's OCR.
  Together with B, the OCR reads only lines inside checks.
- **A. Timing on the page (do first).** After Extract All, show one line: pages, checks, OCR lines read
  and seconds, total and per page. Without it, we can't tell whether B or C helped. No diag script.
- **B. Read only the lines we use (statement pages).** Run Surya detection on the page, keep only the
  line boxes whose centre is inside a check box or its caption band (the same test `extract_page`
  already uses), and run recognition on those lines only. Kept lines are read from the same pixels as
  now, so the results should not change. Expected to be the biggest win (cause 2). One change per run:
  Uma compares the review table with the last run by eye, as with the OCR tuning in Oct.
- **C. Batch Surya calls.** Send several pages or crops to Surya in one call, for example 4 at a time.
  The progress bar then moves in steps of 4. On CPU the gain may be small, so A decides whether to keep it.
- **D. Lighter reruns.** Show page thumbnails downscaled to about 300 px wide, and build the Excel bytes
  once per edit instead of on every rerun. This fixes the sluggish table (cause 4), not OCR.

Out of scope: a GPU, a different OCR engine, lower DPI or cropping to the payee strip only.
Those change what gets read, and the Oct tuning showed accuracy is fragile.

## Contract (write first, IMP). Fake OCR engine, no Surya needed
```gherkin
Feature: Check Extractor speed

  Scenario: A statement page reads only lines inside checks and their captions
    Given a statement page with 2 check boxes
    And detected lines "ACME BANK STATEMENT" in the page header,
        "Pay to the order of KLMN Supply $ 85.50" inside check 1,
        and "Check #1043 03/02/2025 $85.50" under check 1
    When the page is extracted
    Then the header line is not sent to recognition
    And check 1 has payee "KLMN Supply", check no. "1043" and amount 85.50

  Scenario: The run reports its timing
    Given 2 pages with 3 checks
    When Extract All finishes
    Then the page shows pages 2, checks 3, lines read and seconds per page
```
(Item C has no scenario because it changes speed, not results. Item D is checked by eye.)

## Decided 15 Dec (Uma)
- **Date is out of scope.** Only some banks print a date. The Statement Extractor already has the date on
  each check row, and `fill_checks` matches by check number and compares the amount. The Check Extractor
  gives check no. + amount (PDF text) and payee (OCR) only.
- **The statement PDFs have real text.** E applies. This is the same idea the Bank Statements page already
  uses (`scripts/pdf_text.py`: text layer first, OCR only for scans).

- **Scope = payee only (15 Dec).** Input is always check pages from bank statement PDFs (1–10 checks per
  page). Output: check no. + amount (PDF text) and payee (OCR). Date and Purpose columns removed.
  The single-photo path and the "Multiple checks per page" toggle are removed. A 1-check page is a
  check page (the old code needed 2+ boxes, so 1-check pages got no printed line and old grading).
  Pages with no PDF text are flagged LOW, not OCR'd.
- **Confidence:** printed check no. + amount, then payee ≥ 0.85 HIGH, ≥ 0.60 MEDIUM, else LOW.
  Real run 15 Dec: most rows LOW. Repro with real `grade()`: a printed line with no date → LOW even at
  payee 0.95. That explains it for banks that print no date.
- **Payee only, chosen 15 Dec (replaces B):** Tesseract (fast, printed text, already used by the Bank
  Statements page) finds the "PAY TO THE ORDER OF" label's position; Surya reads only the strip right
  of the label, on the label's row, to the check's right edge. Strips are cut at the page's own scale,
  NOT enlarged (the enlarged re-read made accuracy worse in Oct). All strips on a page go to Surya in
  one call. Label not found → LOW, flagged "payee label not found", no Surya read.
  Uma judges the first real run by eye against the 15 Dec run.
- Contract: `bookkeeping/features/check_extractor_speed.feature`.

## Open questions for Uma
1. On the laptop, how slow is it: minutes per page, or the whole run? Is "Multiple checks per page" on?
2. Is the first run after a Streamlit restart slower than later runs? If so, cause 5 is part of it.
