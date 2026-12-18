# APPROVED (18 Dec 2026) - BUILT. Item 2a of check 4 v0.1.
# Marks: @new = new obligation, red until built | @keep = pins current behaviour
# Documents are synthetic text PDFs made by the test, one line of text per box; extract_local is a
# fake that records its calls. Names, EINs and amounts are invented (ACME, KLMN).
# A "W-2 page" = a page with a text layer showing "W-2" and "Employer identification number".
# The guard reads the ORIGINAL file's text on this machine (no model, nothing sent), in every mode.
# Different EINs in local mode: see 04 (item 2b). In API mode they stay not handled.
# 18 Dec 2026 (user-approved): the two-EIN examples here became the same-EIN, different-box-1 file.

Feature: Several W-2s in one file are caught before copy-page dedup
  Copy-page dedup drops every copy page after the first. That is right for Copy B / C / 2 of one W-2,
  and wrong when the file holds two different W-2s. Before dedup, run.py reads the EIN and box 1 from
  each W-2 page. Same EIN and same box 1 on every W-2 page = copies, dropped as today. Anything else =
  more than one W-2: nothing is dropped as a copy, the file is not extracted, and the lines it feeds
  are INCOMPLETE.

  Background:
    Given the return has wages 75000 and federal withholding 12000

  @new
  Scenario Outline: The guard decides from EIN and box 1 on each W-2 page
    Given the document "acme_w2.pdf" with W-2 pages "<pages>"
    When run.py runs with --mode local
    Then the file is <outcome>

    Examples:
      | pages                                                                    | outcome                                        |
      | 12-3456789 75000.00 / 12-3456789 75000.00 / 12-3456789 75000.00          | extracted once, pages 2 and 3 dropped as copies |
      | 12-3456789 75000.00                                                      | extracted once, nothing dropped                 |
      | 12-3456789 75000.00 / 12-3456789 50000.00                                | not handled                                    |
      | 12-3456789 75000.00 / (no EIN) 75000.00                                  | not handled                                    |
      | 12-3456789 75000.00 / 12-3456789 (no box 1)                              | not handled                                    |

  @new
  Scenario: A file not handled feeds INCOMPLETE, never FLAG
    # why: item 2a - wages from one of two W-2s would show as a false FLAG
    Given the document "acme_w2.pdf" with W-2 pages "12-3456789 75000.00 / 12-3456789 50000.00"
    When run.py runs with --mode local
    Then extract_local is not called for "acme_w2.pdf"
    And the wages row is "INCOMPLETE - document 1 skipped: multiple documents in one file - not handled"
    And the federal withholding row is "INCOMPLETE - document 1 skipped: multiple documents in one file - not handled"

  @new
  Scenario: Lines the file does not feed compare as before
    Given the document "acme_w2.pdf" with W-2 pages "12-3456789 75000.00 / 12-3456789 50000.00"
    And the document "klmn_1099-int.pdf" whose extraction gives taxable interest 1900
    And the return has taxable interest 1900
    When run.py runs with --mode local
    Then the taxable interest row is "MATCH"

  @keep
  Scenario: A page with no text layer is not a W-2 page for the guard
    # why: it cannot be read; extraction already lists it as UNREAD
    Given the document "acme_w2.pdf" with pages "W-2 12-3456789 75000.00 Copy B / (image) / W-2 12-3456789 75000.00 Copy C"
    When run.py runs with --mode local
    Then the file is extracted once, page 3 dropped as a copy

  @keep
  Scenario: Files that are not W-2s keep today's copy-page dedup
    Given the document "klmn_1099-int.pdf" with pages "Form 1099-INT Copy B / Copy 1 For state tax department"
    When run.py runs with --mode local
    Then the file is extracted once, page 2 dropped as a copy
