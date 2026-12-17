# Card: Check Extractor speed

Status: BUILT 16 Dec 2026 (Contract 16/16), awaiting Uma's first real run. Repo: `findata-utils`.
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

## Built 16 Dec (replaces build items A-E and the first inline contract)
- `load_pages` returns `(page_no, image, PDF words)`; words are scaled to the 200 DPI picture.
- `extract_all(pages, label_finder, reader)`: check boxes (OpenCV) -> check no. and amount from the
  PDF words under each check -> `tesseract_label_finder` finds "PAY TO THE ORDER OF" -> one
  `SuryaEngine.read_strips` call per page, recognition only (no detection pass).
- Strip: from just right of the label to the check's right edge; from 1 label height above the label
  row to 0.3 below (`STRIP_PAD_ABOVE/BELOW`), for handwriting that rises over the line.
- Flag is the reason as text ("no PDF text", "payee label not found", "no check no.", "payee unclear",
  "no vendor match"); blank = no look needed.
- Page: no "Multiple checks per page" toggle, no Date/Purpose columns, run summary line under Step 2.
- Check register reads only Check No., Amount, Payee (`check_register.py`), so it is unaffected.
- Smoke run with real Tesseract + Surya on a made-up page: both payees read, both HIGH.
  Surya's first call includes ~15 s warm-up; judge speed on the second run after a restart.

## 17 Dec: first real run, label finder fixed
- Real run (20 pages, 164 checks): only 5 payee strips read, 124 s. The printed label on statement
  check images is ~10 px high; Tesseract on the whole page missed it.
- `diag_labels.py` on one real statement (3 pages, 21 checks): label found on 1/21 checks with the whole page,
  15/21 per check enlarged 2x, 16/21 at 3x, 17/21 at 3x + contrast + sharpen.
- Chosen (Uma): the last one, i.e. `tesseract_label_finder` now reads each check cut out, enlarged
  `LABEL_SCALE` = 3, contrast stretched and sharpened (about +2.6 s per page). New Contract scenario:
  real Tesseract on a made-up 8-check page with a 10 px label (failed 5/8 before, passes 8/8). Contract 17/17.
- Still open: the other 4/21. Next = look at their per-check lines in the diag file (partial label read?);
  a fallback reading the usual payee spot (28-62% down, left 80%, capped MEDIUM) was proposed, not approved.

## 17 Dec: check no. / amount were one check off
- Second real run: many more payees read, but the handwriting is poor, so this client's payees need manual
  correction anyway (next decision: strip picture beside an editable payee, and/or match to known payees).
- Each row's check no. and amount belonged to the check below it. This client's statement prints the
  "Check number ... Amount ..." line **above** each check; the code (since Phase 1) only looked under it.
  No cross-check existed since check no. stopped being read from the check itself.
- `diag_labels.py` now compares the PDF number above/below with the number Tesseract reads printed in the
  top 40% of the check (way D words, no extra OCR): real statement 21 checks = above 16, below 0,
  none 4 (a number read, matching neither), nothing read 1.
- Built (Uma approved 4 scenarios): per page, the side whose PDF numbers match the printed numbers wins;
  no evidence -> the side with more PDF check numbers; tie -> below. The review picture includes the line
  on the chosen side. Contract 21/21.
- Flag narrowed (approved, 17 Dec): the PDF line comes from the bank and is tallied, so it is right. A
  printed number that matches no check on the page is a Tesseract misread: no flag. Only a number that is
  ANOTHER check's PDF line flags "check no. on the check reads N, which is another check's line" (a pairing
  error; the PDF value is kept). No number read is not flagged. Contract 22/22.

## 17 Dec: account no. as check no.; payees from the client lookup
- The page header "Account number: 1234" was read as check 1's no.: the caption regex made
  "Check" optional and check 1's above-band reaches the header. Now "Check/Chk/Ck" is required
  and the caption line nearest the check wins. Contract outline, 4 header styles.
- Payees come only from lookup files uploaded on the check page ("Payee lookup", CSV/XLSX, one or
  more): the contractor lookup the Statement Extractor downloads and/or a Tagger lookup. COGS and
  Independent Contractor rows are payees, and so are rows with a blank tag (17 Dec); Rent etc. are not. The page never reads or writes the Tagger's lookups
  folder (data safety; the client dropdown is gone). A read that matches nobody leaves Payee
  blank, keeps the OCR text in Payee (OCR), and flags "type payee". Saving typed corrections is
  dropped for now (the correcting interface is too clunky to use). Contract
  `check_payee_lookup.feature` 6/6 (`pm.load_matcher_from_uploads`).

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

## Open for Uma
1. Second real run (after the 17 Dec label fix): compare by eye with the 15 Dec run, and read the summary line's seconds per page.
2. If tall handwriting is cut off, raise `STRIP_PAD_ABOVE` (one number in `check_extractor.py`).
