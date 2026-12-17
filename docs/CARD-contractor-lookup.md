# Card: Contractor lookup from bank statements

Status: READY TO BUILD (15 Dec 2026). Repo: `findata-utils`.

## Flow (3 steps, nothing else)
1. Upload the bank statements and the check register.
2. Extract the contractor names, with no duplicates.
3. Download the lookup file.

## Where: Statement Extractor page (`stock_processor/bank_statements_page.py`)
Step 1 already exists there: statement upload plus optional Check Extractor register, and `fill_checks`
writes the payee into "Check #N" rows. Add one section under the extraction result:
**"Contractor lookup"**, with a table and a download button. No new page, no new upload.

## Step 2 — which rows, which name
- **Rows:** money out only, and only these two:
  - Zelle lines
  - check rows with status `payee filled`
  Everything else is excluded, including ACH (Uma, 15 Dec).
- **Name (regex, not an LLM; decided 15 Dec):**
  - Checks: the register payee as written.
  - Zelle: take the text after TO, and keep only the words with no digits, dropping a short list
    of rail words (ZELLE, PAYMENT, TO, FROM, REF, CONF, CONFIRMATION, ID, SENT). Ref and
    confirmation codes contain digits, so they drop out whatever the bank's format.
  - A memo after the word "for" (any case) is dropped: the name stops before "for" (Uma, 16 Dec;
    real case: a Spanish memo glued onto the name). Without "for", the line is kept whole.
  - Edge cases (a letters-only code, a memo without "for", "A1 Roofing") are fixed by the preparer in the
    review table. Add a rule only when a real case shows up.
  - `_extract_vendor` is unchanged; the Zelle name rule is a new function.
- **No duplicates:**
  - The key is the name uppercased, with punctuation and extra spaces removed. One row per key,
    showing the first-seen spelling.
  - Near-duplicates ("J SMITH" vs "JOHN SMITH") are flagged in a `Possible duplicate of` column
    (the same difflib check as `_similar_history`), not merged. The preparer merges them by editing
    the table.

## Step 3 — output = the lookup, in the tagger's format
`{client_id}_lookup.csv`: `vendor_name, tag, subcategory, source, date_tagged`.
- `tag` = `Independent Contractor`
- `subcategory` = `Contract Labor – {name}`, which is the Wave account (confirmed for Suresh)
- `source` = `contractor_extract`

The on-screen table also shows payment count, total and rails (Zelle/check). The preparer deletes any
non-contractor (family, personal Zelle) before downloading. The total is also the 1099-NEC
threshold check: $600 for 2025 payments, $2,000 for 2026.

**17 Dec:** still a **Download lookup** button (`lookup_csv`, columns `LOOKUP_COLS`); nothing is
written to the lookups folder (data safety). The preparer uploads the file on the Check Extractor
page to match check payees. A short-lived "Add to client lookup" button that wrote into the Tagger
folder was removed. Contract 5/5.

## Data safety
Runs locally. No Claude call. Tests use invented names only.

## Contract (write first, IMP)
```gherkin
Feature: Contractor lookup from bank statements

  Scenario: Two Zelle payments and a check to one person give one lookup row
    Given the statement rows
      | description                                          | amount  |
      | Zelle Payment To ACME Supply Ref 123 Conf KLMN7788AB | -500.00 |
      | Zelle Payment To ACME SUPPLY Ref 456 Conf KLMN9911CD | -300.00 |
      | Check #1043                                          | -200.00 |
    And the check register has 1043 paid to "Acme Supply" for 200.00
    When the contractor lookup is built
    Then it has one row "ACME Supply", 3 payments, total 1000.00, rails "Zelle, check"
    And its subcategory is "Contract Labor – ACME Supply"

  Scenario: Card purchases, transfers and ACH are not contractors
    Given the statement rows "Card Purchase 03/02 ACME HARDWARE", "Online Transfer to CHK 1234" and "ORIG CO NAME:KLMN POWER"
    When the contractor lookup is built
    Then it is empty

  Scenario: Near-duplicate names are flagged, not merged
    Given Zelle payments to "J Smith" and "John Smith"
    When the contractor lookup is built
    Then there are two rows and "J Smith" shows "Possible duplicate of: John Smith"

  Scenario: A Zelle memo after "for" is not part of the name
    Given the statement rows
      | description                                                  | amount  |
      | Zelle payment to ACME BUILDERS for "XXXX tile"; Conf# a1b2c3 | -400.00 |
      | Zelle payment to KLMN For Labor Conf# d4e5f6                 | -250.00 |
      | Zelle payment to JOSE Conf# g7h8i9                           | -100.00 |
    When the contractor lookup is built
    Then the names are "ACME BUILDERS", "KLMN" and "JOSE"
```

## Parking lot
- The editable review table (here and in the Tagger) is hard to use: no sorting, not friendly.
  Redesign later (Uma, 16 Dec).
