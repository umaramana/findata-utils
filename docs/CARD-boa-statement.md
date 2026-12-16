# Card: Bank of America checking on the Statement Extractor

Status: DRAFT (16 Dec 2026), contract waiting for Uma's approval. Repo: `findata-utils`.
Why: a client's statements are BoA business checking. The format list has no BoA, and "Regions checking"
fails with `statement period line not found ("... through ...")`.
Layout source: `bankdetails_dataextraction/scripts/boa_dump.txt` (one statement, masked, not committed).
One sample only, so other BoA layouts (personal checking, savings, credit card) are out of scope.

## What the BoA text looks like (from the dump)
| Part | Text layer |
|---|---|
| Period | `for January 1, 2026 to January 31, 2026` (page 1) and `... ! Account # ... ! January 1, 2026 to January 31, 2026` on every page header |
| Account summary (page 1) | Label and amount on separate lines: `Beginning balance on January 1, 2026` / `$52,757.27`, `Deposits and other credits` / `57,321.92`, `Withdrawals and other debits` / `-27,580.63`, `Checks` / `-27,333.00`, `Service fees` / `-0.00`, `Ending balance ...` / `$55,165.56` |
| Section rows | One row is 3+ lines: `01/05/26`, then 1-3 description lines, then the amount alone (`-1,000.00`, `821.92`). Column titles `Date` / `Description` / `Amount` repeat under each heading |
| Sections | `Deposits and other credits`, `Withdrawals and other debits` (and `... - continued`), `Checks`, `Service fees`, `Daily ledger balances` (ignored) |
| Card sub-block | Inside Withdrawals: `Card account # XXXX XXXX XXXX 7014`, rows, then `Subtotal for card account # ...` / `-$459.36` (not a row, not the section total) |
| Section totals | `Total deposits and other credits` / `$57,321.92`, `Total withdrawals and other debits` / `-$27,580.63`, `Total checks` / `-$27,333.00`, `Total # of checks` / `21` |
| Checks table | Two columns, read across: `01/02/26` / `637` / `-1,700.00` / `01/23/26` / `753*` / `-2,070.00` ... A `*` after the number marks a gap in the sequence |
| Noise | `continued on the next page` is followed by marketing text until the next page header; long legal pages (page 2) and "This page intentionally left blank" pages; card-detail lines like `RECURRING ...` belong to the row above |
| Zelle | `Zelle payment to  NAME Conf# A8BCD2EF3` (sometimes two spaces after "to") |

## Build
- New parser `bankdetails_dataextraction/scripts/extract_boa_txns.py` with `parse_statement(pages)` and
  `reconcile(result)`, same shape as Regions (`transactions` with date, description, amount, section;
  `printed_totals`; `unparsed`). Sections named `Deposits & Credits`, `Withdrawals`, `Checks`, `Fees`
  like Regions, so the workbook, `fill_checks` and the Contractor lookup work unchanged.
- Add `'Bank of America checking': ...` to `FORMATS` in `stock_processor/bank_statements.py`.
- Check rows get description `Check #637`, as Regions does, so the check register fills the payee.
- The reconcile also checks beginning + credits - debits - checks - fees = ending, using the page 1 summary.

Out of scope: BoA credit card, BoA savings, scanned BoA statements (this one has real text), Daily ledger balances.

## Notes for the Check Extractor (separate card)
The check-image pages (7-9) have text lines `Check number: 637 ! Amount: $1,700.00`, not the
`Check #1043 $85.50` shape in `check_extractor_speed.feature`. Where these lines sit relative to each
check image is not known from the dump. This needs checking before the Check Extractor contract is final.

## Contract
`stock_processor/features/boa_statement/boa_statement.feature`
