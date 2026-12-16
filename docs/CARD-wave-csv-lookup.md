# Card: Wave bank-transactions CSV into the Contractor lookup

Status: DRAFT (16 Dec 2026), contract waiting for Uma's approval. Repo: `findata-utils`.
Why: for some clients the bank statement is already extracted into Wave. We only need the contractor
names, so the Wave export should feed the Contractor lookup without any PDF step.

## Input (from Uma, 16 Dec)
Columns: `DATE`, `DESCRIPTION`, `DEBIT (In Business Currency)`, `CREDIT (In Business Currency)`,
`BALANCE (In Business Currency)`. Checks read `check 637`, with no payee.
Not yet known from a real file: whether report-title lines come before the header, the date format,
and whether a Zelle payment sits in DEBIT or CREDIT. The parser is built not to depend on these (below).

## Build
- New format `'Wave transactions CSV'` in `FORMATS` (`stock_processor/bank_statements.py`), parser in
  `bankdetails_dataextraction/scripts/extract_wave_csv.py`. The Statement Extractor uploader also
  accepts `.csv`. For this format the page passes the CSV text as one page.
- Everything after parsing is unchanged: the check register fills `Check #637`, the Excel download,
  and the Contractor lookup.
- Header row: the first line that has a DATE and a DESCRIPTION column; lines above it are skipped.
  Columns are matched by their first word (DEBIT, CREDIT, BALANCE), so "(In Business Currency)" can change.
- Money in or out: read from the BALANCE column. If the balance goes up on DEBIT rows, DEBIT is money in
  (Wave's normal way for a bank account); if it goes down, DEBIT is money out. No balance → an error saying so.
- Rows: money out → section `Withdrawals` (checks → `Checks`), money in → `Deposits & Credits`.
  `check 637` / `Check #637` / `CHECK 637` all become `Check #637` so the register fills it.
- Amounts: `$1,000.00`, `1000`, `(50.00)` all read. Dates: `2026-01-05`, `01/05/2026`, `Jan 5, 2026`.
- A row with neither debit nor credit (e.g. "Starting Balance") is skipped. A row with an amount but a
  date that can't be read goes to `unparsed`, so nothing is dropped silently.
- No printed totals in a Wave CSV, so the totals check shows "no printed total" for each section.

Out of scope: other Wave reports, Wave CSVs for several accounts at once.

## Contract
`stock_processor/features/wave_csv/wave_csv.feature`
