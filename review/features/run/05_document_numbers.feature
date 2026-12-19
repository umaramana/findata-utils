# Fix 1 of "Six fixes from real runs" (19 Dec 2026). BUILT.
# A document's number is its position in --docs (the files sorted by name, as run.py reads them),
# 1 to n, counting every PDF: skipped, failed and extracted alike. The same number is used everywhere
# in the report: the INCOMPLETE reasons and a "#" column next to File in every table that lists files
# (Step 0 redaction, Step 1 extraction trace, A/B summary, unread documents).
# A split file's results ("<file> (employer k of n)") carry the number of the file they came from.
# Marks: @new = new obligation, red until built
# Documents are synthetic text PDFs made by the test. Names and amounts are invented (ACME, KLMN).

Feature: Documents are numbered by their position in --docs

  Background:
    Given the return has wages 115000 and federal withholding 18000

  @new
  Scenario: A skipped document keeps its --docs number in the reason
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf, c_klmn_w2.pdf"
    And "c_klmn_w2.pdf" is skipped by the eligibility gate
    When run.py runs with --mode local
    Then the wages row is "INCOMPLETE - document 3 skipped: synthetic: not eligible"

  @new
  Scenario: A document that fails keeps its --docs number in the reason
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf, c_klmn_w2.pdf"
    And the extraction of "b_acme_w2.pdf" raises any other error
    When run.py runs with --mode local
    Then the wages row is "INCOMPLETE - document 2 failed: extraction error"

  @new
  Scenario: The extraction trace shows each file's number
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf, c_klmn_w2.pdf"
    And "b_acme_w2.pdf" is skipped by the eligibility gate
    When run.py runs with --mode local
    Then the extraction trace lists "a_acme_1099int.pdf" as document 1
    And the extraction trace lists "c_klmn_w2.pdf" as document 3
    And the unread table lists "b_acme_w2.pdf" as document 2

  @new
  Scenario: The redaction table uses the same numbers
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf"
    When run.py runs with --mode api
    Then the redaction table lists "a_acme_1099int.pdf" as document 1
    And the redaction table lists "b_acme_w2.pdf" as document 2
    And the extraction trace lists "b_acme_w2.pdf" as document 2

  @new
  Scenario: A split file's employers carry the file's number
    Given the documents "a_acme_1099int.pdf"
    And the document "b_acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | box 2    | copy   |
      | 12-3456789 | 75000.00 | 12000.00 | Copy B |
      | 98-7654321 | 40000.00 | 6000.00  | Copy B |
    When run.py runs with --mode local
    Then the extraction trace lists "b_acme_w2.pdf (employer 1 of 2)" as document 2
    And the extraction trace lists "b_acme_w2.pdf (employer 2 of 2)" as document 2
