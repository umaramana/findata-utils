Feature: Check Extractor speed (docs/CARD-check-extractor-speed.md)
  Input is always check pages taken from bank statement PDFs (1-10 checks per page, real PDF text).
  Check no. and amount come from the PDF text under each check. Tesseract finds the printed
  "PAY TO THE ORDER OF" label; Surya reads only the strip right of it, normal size, one call per page.
  No date, no memo, no single-photo path. Both OCR engines are fakes in the tests. Names are invented.

  # ── Check no. and amount from the PDF text ───────────────────────────────

  Scenario: Check no. and amount come from the PDF text, payee from OCR
    Given a check page with 2 checks
    And the PDF text "Check #1043 $85.50" under check 1 and "Check #1044 $1,200.00" under check 2
    And the OCR reads "Pay to the order of KLMN Supply $ 85.50" inside check 1
    And the OCR reads "Pay to the order of ACME Roofing $ 1,200.00" inside check 2
    When the page is extracted
    Then check 1 has check no. "1043", amount 85.50 and payee "KLMN Supply"
    And check 2 has check no. "1044", amount 1200.00 and payee "ACME Roofing"

  Scenario: The PDF text wins over a misread amount inside the check
    Given a check page with 2 checks
    And the PDF text "Check #1043 $85.50" under check 1
    And the OCR reads "Pay to the order of KLMN Supply $ 86.50" inside check 1
    When the page is extracted
    Then check 1 has amount 85.50

  Scenario: A page with one check is still a check page
    Given a check page with 1 check
    And the PDF text "Check #1043 $85.50" under check 1
    And the OCR reads "Pay to the order of KLMN Supply $ 85.50" inside check 1
    When the page is extracted
    Then check 1 has check no. "1043", amount 85.50 and payee "KLMN Supply"

  Scenario: A page with no PDF text is flagged, not OCR'd
    Given a scanned page with 2 checks and no PDF text
    When the page is extracted
    Then every check on it is LOW and flagged "no PDF text"
    And nothing is sent to recognition

  # ── Payee only: Tesseract finds the label, Surya reads the strip next to it ─
  # Fake label finder = Tesseract word boxes; fake reader = Surya, records each call and strip.

  Scenario: Only the strip right of the payee label is read, at normal size
    Given a check page with 2 checks
    And the label finder sees "PAY TO THE ORDER OF" in check 1 and in check 2
    When the page is extracted
    Then the reader gets one strip per check
    And each strip starts right of its label, spans the label's row and runs to the check's right edge
    And each strip is at the page's own scale, not enlarged

  Scenario: All strips on a page go to the reader in one call
    Given a check page with 3 checks, each with a payee label
    When the page is extracted
    Then the reader is called once, with 3 strips

  Scenario: A label split over two lines still finds the strip
    Given a check page with 2 checks
    And the label finder sees "PAY TO THE" above "ORDER OF" in check 1
    When the page is extracted
    Then check 1's strip starts right of the wider of the two, and spans both lines

  Scenario: The amount box in the strip is not part of the payee
    Given a check page with 2 checks
    And the reader reads "KLMN Supply $ 85.50" from check 1's strip
    When the page is extracted
    Then check 1 has payee "KLMN Supply"

  Scenario: No payee label found
    Given a check page with 2 checks
    And the label finder sees no payee label in check 2
    When the page is extracted
    Then check 2 is LOW and flagged "payee label not found"
    And no strip from check 2 is sent to the reader

  # ── Output ───────────────────────────────────────────────────────────────

  Scenario: The table has no date or memo
    Given a check page with 2 checks
    When the page is extracted
    Then the table columns are Source, Page, Check #, Check No., Amount, Payee, Confidence, Flag
    # plus Payee (OCR) when a client is picked

  # ── Confidence ───────────────────────────────────────────────────────────

  Scenario Outline: Confidence comes from the printed line and the payee only
    Given a check whose PDF text is "<printed>"
    And its payee "<payee>" read at <conf> confidence
    When it is graded
    Then its confidence is <grade>

    Examples:
      | printed            | payee       | conf | grade  |
      | Check #1043 $85.50 | KLMN Supply | 0.95 | HIGH   |
      | Check #1043 $85.50 | KLMN Supply | 0.70 | MEDIUM |
      | Check #1043 $85.50 |             | 0.00 | LOW    |
      | Check #1043        | KLMN Supply | 0.95 | LOW    |
      | $85.50             | KLMN Supply | 0.95 | LOW    |

  # ── Timing ───────────────────────────────────────────────────────────────

  Scenario: The run reports its timing
    Given 2 check pages with 3 checks in all
    When all pages are extracted
    Then the run summary shows 2 pages, 3 checks, the number of strips read and seconds per page
