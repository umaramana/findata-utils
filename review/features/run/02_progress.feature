# APPROVED (18 Dec 2026) - BUILT. Item 4 of check 4 v0.1. The "W-2 guard" row is wired in item 2a.
# Marks: @new = new obligation, red until built
# run.py is called with synthetic text PDFs; extract_local is a fake whose answer each scenario
# gives. Names are invented (ACME, KLMN).

Feature: One progress line per document on stderr
  After each document run.py prints "doc i/N done, <time>, <state>" to stderr.
  <state> is read, partial, UNREAD, failed or skipped.
  <time> is how long that document took, in seconds with one decimal ("4.2s").
  The line never has a file name or a value in it, so it is safe on a real document.

  @new
  Scenario: Each document gets one line, in order
    Given the documents "acme_w2.pdf, klmn_w2.pdf, klmn_1099-int.pdf"
    And every extraction returns state "extracted"
    When run.py runs with --mode local
    Then stderr has exactly these lines, with any time:
      | doc 1/3 done, <time>, read |
      | doc 2/3 done, <time>, read |
      | doc 3/3 done, <time>, read |
    And each time matches "^\d+\.\ds$"

  @new
  Scenario Outline: The state word comes from how the document went
    Given the documents "acme_w2.pdf"
    And the extraction <outcome>
    When run.py runs with --mode local
    Then stderr has the line "doc 1/1 done, <time>, <state>"

    Examples:
      | outcome                                         | state   |
      | returns state "extracted"                       | read    |
      | returns state "reduced confidence"              | read    |
      | returns state "partial" with some page read     | partial |
      | has every page UNREAD (no text layer)           | UNREAD  |
      | raises UnreadableDocument (file cannot be open) | UNREAD  |
      | raises any other error                          | failed  |
      | is skipped by the eligibility gate              | skipped |
      | is skipped by the W-2 guard (not handled)       | skipped |

  @new
  Scenario: No file name and no value is printed
    Given the documents "acme_w2.pdf, klmn_1099-int.pdf"
    And the extraction of "acme_w2.pdf" returns box_1_wages = 75000.00
    When run.py runs with --mode local
    Then no stderr progress line contains "acme", "klmn", ".pdf" or "75000"

  @new
  Scenario: A document the gate skips still gets its line, as skipped
    # why: i/N counts every PDF in --docs, so the count always reaches N (user, 18 Dec 2026)
    Given the documents "acme_w2.pdf, klmn_consolidated.pdf"
    And "klmn_consolidated.pdf" is skipped by the eligibility gate
    When run.py runs with --mode local
    Then stderr has the line "doc 2/2 done, <time>, skipped"

  @new
  Scenario: Both mode prints one set of lines per mode
    # why: proposal - each mode reads every document, so each pass counts 1..N
    Given the documents "acme_w2.pdf, klmn_w2.pdf"
    When run.py runs with --mode both
    Then stderr has 4 progress lines: "doc 1/2", "doc 2/2", "doc 1/2", "doc 2/2"
