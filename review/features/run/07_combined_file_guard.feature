# Fix 4 of "Six fixes from real runs" (user, 19 Dec 2026) - BUILT.
# Marks: @new = new obligation, red until built | @keep = pins current behaviour
# Documents are synthetic text PDFs made by the test. Names, EINs and amounts are invented (ACME, KLMN).
# Before extraction, run.py reads each page's text layer on this machine (no model, nothing sent) for
# form titles: W-2, 1099-INT, 1099-DIV, 1099-B, 1099-R, 1099-NEC, 1099-MISC, 1098, 1098-T, K-1, SSA-1099.
# A form title = the form's number and its printed name ("Form W-2 Wage and Tax Statement",
# "Form 1099-INT Interest Income"), with at most one line between them, the name in Title Case or
# CAPITALS. A form number mentioned in a sentence or in a lower-case box label is not a title.
# W-2 instruction pages ("Notice to Employee" / "Instructions for Employee") are not read for titles.
# Copy pages of one form show the same title, so they count once.
# Runs after the eligibility gate and before the W-2 guard, in every mode.

Feature: A file holding more than one form type is not extracted
  A file with two form types (a W-2 and a 1099-INT) would be read as one form, and the other form's
  amounts would be lost or land on the wrong line. Such a file is "combined file - not handled":
  it is not extracted, its progress state is "skipped", and all five lines are INCOMPLETE.

  @new
  Scenario Outline: A W-2 and a 1099-INT in one file make every line INCOMPLETE
    Given the document "acme_combined.pdf" with pages "W-2 12-3456789 75000.00 Copy B / Form 1099-INT Interest Income"
    And the return has wages 75000 and federal withholding 12000
    When run.py runs with --mode <mode>
    Then no extraction is called for "acme_combined.pdf"
    And stderr has the line "doc 1/1 done, <time>, skipped"
    And the unread table lists "acme_combined.pdf" as "combined file - not handled"
    And every line row is "INCOMPLETE - document 1 skipped: combined file - not handled"

    Examples:
      | mode  |
      | local |
      | api   |

  @keep
  Scenario: A W-2 with its instruction pages is unchanged
    Given the document "acme_w2.pdf" with pages "W-2 12-3456789 75000.00 Copy B / Notice to Employee - see the Form 1040 instructions / Instructions for Employee - Form W-2 box 1"
    And the extraction of "acme_w2.pdf" returns box_1_wages = 75000.00
    And the return has wages 75000
    When run.py runs with --mode local
    Then the file is extracted once, nothing dropped
    And the wages row is "MATCH"

  @keep
  Scenario: A single 1099-INT with a copy page is unchanged
    Given the document "klmn_1099-int.pdf" with pages "Form 1099-INT Interest Income Copy B / Form 1099-INT Interest Income Copy 2"
    And the extraction of "klmn_1099-int.pdf" returns box_1_interest_income = 1900.00
    And the return has taxable interest 1900
    When run.py runs with --mode local
    Then the file is extracted once, page 2 dropped as a copy
    And the taxable interest row is "MATCH"
