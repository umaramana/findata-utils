# APPROVED (18 Dec 2026, item 1 of check 4 v0.1) - option A for the eligibility side finding
# (SPEC-revision-extraction.md). Proposed 16 Nov 2026. Change at approval: K-1 and 1099-OID also feed
# tax-exempt interest (K-1 tax-exempt code and 1099-OID box 11 both land on 2a).
# Marks: @keep = stays as is | @generic = make generic before tax-client use |
#        @client-data = move out of code into a per-client file | @parked = known, left as is for now (PARKING_LOT.md)
# The Drake return and the source documents are synthetic PDFs written by the test. Extraction is faked
# (each scenario says what was extracted). Names are invented (ACME, KLMN).
#
# Line names used below, and the Form 1040 line each one is compared against:
#   wages = 1a | federal withholding = 25a | tax-exempt interest = 2a | taxable interest = 2b | ordinary dividends = 3b

Feature: Lines fed by a document the eligibility gate skipped show INCOMPLETE
  A document the eligibility gate skips (SPEC.md §5.2) never reaches extraction, so its amounts are
  missing from the source totals. A line it can feed is INCOMPLETE: it names the skipped document and the
  reason, and is never FLAG or MATCH. Lines it cannot feed compare as before.

  Background:
    Given the Drake return shows
      | line                | amount |
      | wages               | 75000  |
      | federal withholding | 12000  |
      | tax-exempt interest | 500    |
      | taxable interest    | 1900   |
      | ordinary dividends  | 250    |

  @keep
  Scenario: compare() is given the skipped documents and their reasons
    # why: compare() cannot mark a line it does not know was short of a document
    Given "klmn_1099-int.pdf" was extracted with taxable interest 1500
    And "acme_consolidated_1099.pdf" was skipped as "consolidated 1099 (1099-B / broker proceeds present)"
    When the documents are compared to the return
    Then the taxable interest row lists skipped "document 1" with reason "consolidated 1099 (1099-B / broker proceeds present)"

  @keep
  Scenario Outline: A line fed by a skipped document is INCOMPLETE, whatever the numbers
    # why: the shortfall is the missing document, not a return error (SPEC.md §5.2); a total that happens
    #      to agree is luck, not a check
    Given "klmn_1099-int.pdf" was extracted with taxable interest <source>
    And "acme_consolidated_1099.pdf" was skipped as "consolidated 1099 (1099-B / broker proceeds present)"
    When the documents are compared to the return
    Then the taxable interest row is INCOMPLETE
    And the taxable interest row says "INCOMPLETE - document 1 skipped: consolidated 1099 (1099-B / broker proceeds present)"

    Examples:
      | source | would have been |
      | 1500   | FLAG            |
      | 1900   | MATCH           |

  @keep @client-data
  Scenario Outline: Each skipped type marks only the lines it can feed
    # why: a skipped 1099-OID cannot explain a dividends gap; marking every line INCOMPLETE would hide real FLAGs
    Given "klmn_1099-int.pdf" was extracted with tax-exempt interest 500 and taxable interest 1900
    And "klmn_1099-div.pdf" was extracted with ordinary dividends 250
    And "acme_skipped.pdf" was skipped as "<reason>"
    When the documents are compared to the return
    Then the rows are
      | line                | status         |
      | tax-exempt interest | <tax-exempt>   |
      | taxable interest    | <taxable>      |
      | ordinary dividends  | <dividends>    |

    Examples:
      | reason                                                           | tax-exempt | taxable    | dividends  |
      | consolidated 1099 (1099-B / broker proceeds present)             | INCOMPLETE | INCOMPLETE | INCOMPLETE |
      | consolidated statement (multiple 1099 sections in one document)  | INCOMPLETE | INCOMPLETE | INCOMPLETE |
      | 1099-OID (original issue discount)                               | INCOMPLETE | INCOMPLETE | MATCH      |
      | Schedule K-1                                                     | INCOMPLETE | INCOMPLETE | INCOMPLETE |

  @keep
  Scenario: The line map is read from the data file, not from code
    # why: the user decided the map is data, so a new mapping is a file edit, not a code change
    Given the line map file says "1099-OID" feeds ordinary dividends only
    And "klmn_1099-int.pdf" was extracted with tax-exempt interest 500 and taxable interest 1500
    And "klmn_1099-div.pdf" was extracted with ordinary dividends 250
    And "acme_oid.pdf" was skipped as "1099-OID (original issue discount)"
    When the documents are compared to the return
    Then the rows are
      | line                | status     |
      | taxable interest    | FLAG       |
      | ordinary dividends  | INCOMPLETE |

  @keep
  Scenario: Two skipped documents on one line are both named, numbered in the order given
    # why: the preparer needs every document that is missing from the total, not just the first
    Given "klmn_1099-int.pdf" was extracted with taxable interest 1500
    And "acme_consolidated_1099.pdf" was skipped as "consolidated 1099 (1099-B / broker proceeds present)"
    And "klmn_k1.pdf" was skipped as "Schedule K-1"
    When the documents are compared to the return
    Then the taxable interest row says "INCOMPLETE - document 1 skipped: consolidated 1099 (1099-B / broker proceeds present); document 2 skipped: Schedule K-1"

  @keep
  Scenario Outline: A line no skipped document feeds compares as before
    # why: option A must not hide a real wages or withholding difference behind a skipped 1099
    Given "acme_w2.pdf" was extracted with wages <wages> and federal withholding 12000
    And "acme_consolidated_1099.pdf" was skipped as "consolidated 1099 (1099-B / broker proceeds present)"
    When the documents are compared to the return
    Then the rows are
      | line                | status     |
      | wages               | <status>   |
      | federal withholding | MATCH      |

    Examples:
      | wages | status |
      | 75000 | MATCH  |
      | 76000 | FLAG   |

  @keep
  Scenario: With nothing skipped, every line compares as before
    # why: the INCOMPLETE status only appears when a document was actually skipped
    Given "klmn_1099-int.pdf" was extracted with taxable interest 1500
    When the documents are compared to the return
    Then the rows are
      | line             | status |
      | taxable interest | FLAG   |

  @keep
  Scenario: The report shows INCOMPLETE rows apart from FLAG rows, without the file name
    # why: a preparer scanning for red FLAG badges must not mistake a coverage gap for a return error
    Given "acme_w2.pdf" was extracted with wages 76000 and federal withholding 12000
    And "klmn_1099-int.pdf" was extracted with taxable interest 1500
    And "acme_consolidated_1099.pdf" was skipped as "consolidated 1099 (1099-B / broker proceeds present)"
    When the documents are compared to the return
    And the HTML report is written
    Then the taxable interest row in the report has the INCOMPLETE badge, not the FLAG badge
    And the wages row in the report has the FLAG badge
    And the comparison section of the report does not contain "acme_consolidated_1099.pdf"

  @keep
  Scenario Outline: run.py and check4_run.py use the one shared eligibility gate
    # why: two copies of the gate drift apart; today run.py has none, so its 2b and 3b come out as false FLAGs
    Given a docs folder with a standalone 1099-INT "klmn_1099-int.pdf" and a consolidated 1099 "acme_consolidated_1099.pdf"
    And extraction is faked to return taxable interest 1500 for "klmn_1099-int.pdf"
    When <driver> runs on the folder
    Then the shared eligibility gate was called once, with both documents
    And "acme_consolidated_1099.pdf" was not extracted
    And the taxable interest row is INCOMPLETE

    Examples:
      | driver        |
      | run.py        |
      | check4_run.py |
