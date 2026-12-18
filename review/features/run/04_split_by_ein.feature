# APPROVED (18 Dec 2026) - BUILT. Item 2b of check 4 v0.1. The 5 scenarios in the brief, plus
# "One employer's extraction fails" and "A page that is not a W-2 in a split file" (both added by the user, 18 Dec 2026),
# and "A W-2 instructions page in a split file" (added by the user, 18 Dec 2026).
# A page in no EIN group is W-2 instructions when it has "Notice to Employee" or "Instructions for Employee",
# no EIN, no amount with cents, and names no other form (1099, 1098, 1095, 5498, W-2G, K-1, 1042-S).
# Anything else (another form named, or not classifiable) is UNREAD.
# Stop rule (user, 18 Dec 2026): if 2b needs a change to extract.py, stop and report; v0.1 ships with 2a only.
# Split mode is local only; in API mode a file with different EINs stays not handled (see 03).
# Each split result is labelled "<file> (employer k of n)" in the report; no EIN is shown.
# Marks: @new = new obligation, red until built
# Documents are synthetic text PDFs made by the test; extract_local is a fake that answers from the
# page it is given and records its calls. Names, EINs and amounts are invented (ACME, KLMN).
# Any group that fails a rule below makes the WHOLE file INCOMPLETE (nothing from it is summed).

Feature: A file with W-2s from different employers is split by EIN
  When the W-2 pages show different EINs, each EIN's pages go to their own temporary PDF.
  Copy-page dedup runs inside each, the existing extractor reads each, and the results are summed
  as separate W-2s.

  Background:
    Given the return has wages 115000 and federal withholding 18000

  @new
  Scenario: Two employers are split and summed
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | box 2    | copy   |
      | 12-3456789 | 75000.00 | 12000.00 | Copy B |
      | 12-3456789 | 75000.00 | 12000.00 | Copy C |
      | 98-7654321 | 40000.00 | 6000.00  | Copy B |
      | 98-7654321 | 40000.00 | 6000.00  | Copy C |
    When run.py runs with --mode local
    Then extract_local is called twice, once per EIN, each time with one page
    And the wages row is "MATCH" with 2 W-2s contributing
    And the federal withholding row is "MATCH"
    And no temporary PDF is left on disk

  @new
  Scenario: True copies are still one W-2
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | state row   | copy   |
      | 12-3456789 | 75000.00 | GA 3000.00  | Copy B |
      | 12-3456789 | 75000.00 | GA 3000.00  | Copy C |
      | 12-3456789 | 75000.00 | GA 3000.00  | Copy 2 |
    And the return has wages 75000
    When run.py runs with --mode local
    Then extract_local is called once, with one page
    And the wages row is "MATCH" with 1 W-2 contributing

  @new
  Scenario: Same EIN with different box 1 stays INCOMPLETE
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    |
      | 12-3456789 | 75000.00 |
      | 12-3456789 | 50000.00 |
      | 98-7654321 | 40000.00 |
    When run.py runs with --mode local
    Then extract_local is not called for "acme_w2.pdf"
    And the wages row is "INCOMPLETE - document 1 skipped: multiple documents in one file - not handled"

  @new
  Scenario: Per-state copies stay INCOMPLETE
    # why: a multi-state W-2 can print a different state on Copy 2; dropping it as a copy loses that state
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | state row   | copy   |
      | 12-3456789 | 75000.00 | GA 3000.00  | Copy B |
      | 12-3456789 | 75000.00 | AL 1200.00  | Copy 2 |
    When run.py runs with --mode local
    Then extract_local is not called for "acme_w2.pdf"
    And the wages row is "INCOMPLETE - document 1 skipped: multiple documents in one file - not handled"

  @new
  Scenario: A W-2 page whose EIN cannot be read stays INCOMPLETE
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    |
      | 12-3456789 | 75000.00 |
      | 98-7654321 | 40000.00 |
      | (none)     | 40000.00 |
    When run.py runs with --mode local
    Then extract_local is not called for "acme_w2.pdf"
    And the wages row is "INCOMPLETE - document 1 skipped: multiple documents in one file - not handled"

  @new
  Scenario: One employer's extraction fails
    # why: decision 5 - one W-2 of two summed would show as a false FLAG
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | box 2    | copy   |
      | 12-3456789 | 75000.00 | 12000.00 | Copy B |
      | 98-7654321 | 40000.00 | 6000.00  | Copy B |
    And the extraction of the pages for EIN "98-7654321" fails
    When run.py runs with --mode local
    Then the wages row is "INCOMPLETE - document 1 failed: employer 2 of 2: extraction error"
    And the federal withholding row is "INCOMPLETE - document 1 failed: employer 2 of 2: extraction error"
    And nothing from "acme_w2.pdf" is summed

  @new
  Scenario: A page naming another form in a split file is listed and makes every line INCOMPLETE
    # why: the split reads only W-2 pages; the other page could feed any line (user, 18 Dec 2026)
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    |
      | 12-3456789 | 75000.00 |
      | 98-7654321 | 40000.00 |
    And "acme_w2.pdf" also has a Form 1099-INT page
    When run.py runs with --mode local
    Then the report lists "acme_w2.pdf" as "UNREAD page 3: not a W-2 page, not read in a split file"
    And every line row is "INCOMPLETE - document 1 UNREAD: page 3 not read: not a W-2 page in a split file"

  @new
  Scenario: A W-2 instructions page in a split file is listed and does not make lines INCOMPLETE
    # why: payroll W-2 PDFs carry "Notice to Employee" / "Instructions for Employee" pages; they feed
    # no line, so treating them as unknown pages would make every payroll W-2 INCOMPLETE (user, 18 Dec 2026)
    Given the document "acme_w2.pdf" with W-2 pages:
      | EIN        | box 1    | box 2    | copy   |
      | 12-3456789 | 75000.00 | 12000.00 | Copy B |
      | 98-7654321 | 40000.00 | 6000.00  | Copy B |
    And "acme_w2.pdf" also has a W-2 instructions page
    When run.py runs with --mode local
    Then the report lists "acme_w2.pdf" as "page 3: W-2 instructions, not read"
    And the wages row is "MATCH" with 2 W-2s contributing
    And the federal withholding row is "MATCH"
