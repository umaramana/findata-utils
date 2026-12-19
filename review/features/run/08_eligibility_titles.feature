# Fix 5 of "Six fixes from real runs" (user, 19 Dec 2026).
# Marks: @new = new obligation, red until built | @keep = pins current behaviour
# Documents are synthetic text PDFs made by the test. Names and amounts are invented (ACME, KLMN).
# These scenarios run the real eligibility gate (eligibility.py) on the synthetic pages.
# The gate decides from the form titles printed on the pages (review/form_titles.py, fix 4): the form
# number and its printed name close together, the name in Title Case or CAPITALS -
# "Form 1099-OID Original Issue Discount", "Schedule K-1 ... Partner's Share of Income",
# "1099-B Proceeds From Broker ...", or a "Consolidated Form 1099" / "Consolidated Tax Statement" heading.
# A form named in a sentence ("see Form 1099-OID"), in a lower-case box label, or in a cited
# publication ("Pub. 1212, Guide to Original Issue Discount") does not make the file ineligible.

Feature: The eligibility gate decides from form titles, not from mentions
  A bank 1099-INT was skipped as "1099-OID" because its instructions mention original issue discount.
  The gate now skips a file only when an ineligible form's title is printed on a page.

  @new
  Scenario Outline: A 1099-INT whose instructions mention OID is eligible and extracted
    Given the document "klmn_1099-int.pdf" with pages:
      | page | line                                                                    |
      | 1    | Form 1099-INT Interest Income                                           |
      | 1    | Copy B For Recipient                                                    |
      | 2    | Instructions for Recipient                                              |
      | 2    | Box 1. Shows taxable interest. Any original issue discount is on Form 1099-OID. |
      | 2    | Form 1099-OID: see Pub. 1212, Guide to Original Issue Discount (OID) Instruments. |
    And the extraction of "klmn_1099-int.pdf" returns box_1_interest_income = 1900.00
    And the return has taxable interest 1900
    When run.py runs with --mode <mode>
    Then "klmn_1099-int.pdf" is extracted
    And the taxable interest row is "MATCH"

    Examples:
      | mode  |
      | local |
      | api   |

  @new
  Scenario Outline: A 1099-INT whose instructions mention another ineligible form is eligible
    Given the document "klmn_1099-int.pdf" with pages:
      | page | line                          |
      | 1    | Form 1099-INT Interest Income |
      | 1    | Copy B For Recipient          |
      | 2    | Instructions for Recipient    |
      | 2    | <mention>                     |
    And the extraction of "klmn_1099-int.pdf" returns box_1_interest_income = 1900.00
    And the return has taxable interest 1900
    When run.py runs with --mode local
    Then "klmn_1099-int.pdf" is extracted
    And the taxable interest row is "MATCH"

    Examples:
      | mention                                                                 |
      | Report sales of securities shown on Form 1099-B on Form 8949.            |
      | Proceeds from broker and barter exchange transactions are not shown here. |
      | Interest you received as a partner is shown on your Schedule K-1.        |
      | Your partner's share of income is not reported on this form.             |
      | Your broker may send a consolidated Form 1099 instead of this form.      |

  @keep
  Scenario Outline: A file whose page carries an ineligible form title is skipped
    Given the document "acme_other.pdf" with pages:
      | page | line     |
      | 1    | <line 1> |
      | 1    | <line 2> |
    And the return has taxable interest 1900
    When run.py runs with --mode local
    Then no extraction is called for "acme_other.pdf"
    And the unread table lists "acme_other.pdf" as "ineligible: <reason>"

    Examples:
      | line 1                   | line 2                                                 | reason                                                         |
      | Form 1099-OID            | Original Issue Discount                                | 1099-OID (original issue discount)                             |
      | Schedule K-1 (Form 1065) | Partner's Share of Income, Deductions, Credits, etc.   | Schedule K-1                                                   |
      | CONSOLIDATED FORM 1099   | 1099-DIV Dividends and Distributions                   | consolidated statement (multiple 1099 sections in one document) |
      | Consolidated Tax Statement | 1099-INT Interest Income                             | consolidated statement (multiple 1099 sections in one document) |
      | 1099-B                   | Proceeds From Broker and Barter Exchange Transactions  | consolidated 1099 (1099-B / broker proceeds present)           |
