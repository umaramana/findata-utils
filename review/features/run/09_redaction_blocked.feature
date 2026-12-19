# Fix 2 of "Six fixes from real runs" (19 Dec 2026). BUILT.
# A file the redaction gate blocks (redaction status REVIEW or FAIL) is never sent to the API. Today its
# INCOMPLETE reason reads "failed: extraction error", as if the API had been called and broke. It must say
# what happened: "document N blocked: redaction REVIEW (not sent to API)" (FAIL the same way). The unread
# table gives the same fixed text, never the gate's exception text (it names the file).
# Local mode never uses the redacted copy, so a blocked file is still extracted there.
# Marks: @new = new obligation, red until built
# Documents are synthetic text PDFs made by the test. Names and amounts are invented (ACME, KLMN).

Feature: A file blocked by the redaction gate says so

  Background:
    Given the return has wages 115000 and federal withholding 18000

  @new
  Scenario Outline: A blocked file's reason names the redaction status
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf"
    And the redaction of "b_acme_w2.pdf" is <status>
    When run.py runs with --mode api
    Then the wages row is "INCOMPLETE - document 2 blocked: redaction <status> (not sent to API)"
    And no extraction is called for "b_acme_w2.pdf"

    Examples:
      | status |
      | REVIEW |
      | FAIL   |

  @new
  Scenario: The unread table gives the same reason, without the gate's message
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf"
    And the redaction of "b_acme_w2.pdf" is REVIEW
    When run.py runs with --mode api
    Then the unread table lists "b_acme_w2.pdf" as "blocked: redaction REVIEW (not sent to API)"
    And the report does not contain "refusing cloud call"

  @new
  Scenario: Local mode still extracts a blocked file
    Given the documents "a_acme_1099int.pdf, b_acme_w2.pdf"
    And the redaction of "b_acme_w2.pdf" is FAIL
    When run.py runs with --mode both
    Then "b_acme_w2.pdf" is extracted
    And the unread table lists "b_acme_w2.pdf" as "blocked: redaction FAIL (not sent to API)"
