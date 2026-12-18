# APPROVED (18 Dec 2026) - item 5 of check 4 v0.1 (added by the user at approval, 18 Dec 2026).
# Changes at approval: a rejected box marks only the line(s) that box feeds (a rejected box that feeds no
# line changes nothing); a summed box the model left out (not_returned) marks the line(s) it feeds; a box
# returned as null (blank on the form) counts as 0, as today; a partly read document compares as usual
# when every summed box came back.
# Marks: @new = new obligation, red until built | @keep = pins current behaviour |
#        @client-data = move out of code into a per-client file
# The Drake return is a synthetic PDF written by the test. Extraction is faked (each scenario says what
# came back). Names are invented (ACME, KLMN).
#
# Line names used below, and the Form 1040 line each one is compared against:
#   wages = 1a | federal withholding = 25a | tax-exempt interest = 2a | taxable interest = 2b | ordinary dividends = 3b
#
# A whole document is "not counted" when:
#   UNREAD - the file cannot be opened, or no page of it was read
#   failed - extraction raised an error
# Its form type comes from the same guess run.py makes today (guess_form_type). Lines fed by form type,
# kept in the line-map data file from item 1:
#   W-2 -> wages, federal withholding | 1099-INT -> tax-exempt, taxable | 1099-DIV -> tax-exempt, dividends
#   form type unknown -> all five lines
# A single box marks only the line it is summed into (the same box -> line mapping compare.py sums with):
#   rejected     - the check rejected the box (it came back null)
#   not returned - the model's reply left the box out

Feature: Lines fed by a document or box that was not counted show INCOMPLETE
  A document that was UNREAD or failed adds nothing to the source totals, so every line it feeds is
  INCOMPLETE. A summed box that was rejected or not returned marks only the line it feeds. An INCOMPLETE
  line gives the reason and is never MATCH or FLAG. Documents are numbered in the same list as skipped
  documents (item 1): skipped and not-counted documents first, in the order given, then extracted
  documents with a missing box, in extraction order. The reason names no file and no amount.

  Background:
    Given the Drake return shows
      | line                | amount |
      | wages               | 75000  |
      | federal withholding | 12000  |
      | tax-exempt interest | 0      |
      | taxable interest    | 0      |
      | ordinary dividends  | 0      |

  @new
  Scenario: An UNREAD 1099-INT makes its lines INCOMPLETE, even when the return shows 0
    # why: 0 from no document agrees with 0 on the return by luck; a MATCH here would hide the missing 1099-INT
    Given "acme_w2.pdf" was extracted with wages 75000 and federal withholding 12000
    And "klmn_1099-int.pdf" was UNREAD (no page has a text layer)
    When the documents are compared to the return
    Then the rows are
      | line                | status     |
      | wages               | MATCH      |
      | federal withholding | MATCH      |
      | tax-exempt interest | INCOMPLETE |
      | taxable interest    | INCOMPLETE |
      | ordinary dividends  | MATCH      |
    And the taxable interest row says "INCOMPLETE - document 1 UNREAD: no page read"

  @new
  Scenario: A rejected W-2 box 1 makes wages INCOMPLETE; federal withholding compares as usual
    # why: the wages sum is short by the rejected box, so a FLAG would blame the return for the extractor's
    #      gap; box 2 came back, so its line is still checked. Box 17 feeds no line, so its rejection changes nothing.
    Given "acme_w2.pdf" was extracted with wages rejected and federal withholding 12000 and state income tax rejected
    When the documents are compared to the return
    Then the rows are
      | line                | status     |
      | wages               | INCOMPLETE |
      | federal withholding | MATCH      |
    And the wages row says "INCOMPLETE - document 1 rejected: box_1_wages"

  @new
  Scenario: A W-2 box 1 the model left out makes wages INCOMPLETE
    # why: a box missing from the reply is unknown, not 0
    Given "acme_w2.pdf" was extracted with wages not returned and federal withholding 12000
    When the documents are compared to the return
    Then the rows are
      | line                | status     |
      | wages               | INCOMPLETE |
      | federal withholding | MATCH      |
    And the wages row says "INCOMPLETE - document 1: box_1_wages not returned"

  @keep
  Scenario: A 1099-INT box 3 returned as null counts as 0
    # why: null means the box is blank on the form, which is a real 0, not a gap
    Given "klmn_1099-int.pdf" was extracted with taxable interest 0 and savings bond interest null
    When the documents are compared to the return
    Then the rows are
      | line             | status |
      | taxable interest | MATCH  |

  @new
  Scenario: A partly read document compares as usual when every summed box came back
    # why: an UNREAD page that held no summed box costs nothing; marking it would bury real FLAGs
    Given "klmn_1099-int.pdf" was extracted from page 1 with taxable interest 0 and tax-exempt interest 0, page 2 UNREAD
    When the documents are compared to the return
    Then the rows are
      | line                | status |
      | tax-exempt interest | MATCH  |
      | taxable interest    | MATCH  |

  @new
  Scenario Outline: An UNREAD or failed document of unknown form type makes every line INCOMPLETE
    # why: with no form type there is no way to know which line it would have fed
    Given "acme_w2.pdf" was extracted with wages 75000 and federal withholding 12000
    And "scan_0042.pdf" <outcome>
    When the documents are compared to the return
    Then all five rows are INCOMPLETE
    And the wages row says "INCOMPLETE - document 1 <reason>"

    Examples:
      | outcome                                | reason                        |
      | was UNREAD (the file cannot be opened) | UNREAD: file cannot be opened |
      | failed (extraction raised an error)    | failed: extraction error      |

  @keep
  Scenario: With every document read, lines compare as today
    # why: INCOMPLETE appears only when a document or box was not counted
    Given "acme_w2.pdf" was extracted with wages 76000 and federal withholding 12000
    And "klmn_1099-int.pdf" was extracted with taxable interest 0
    When the documents are compared to the return
    Then the rows are
      | line                | status |
      | wages               | FLAG   |
      | federal withholding | MATCH  |
      | taxable interest    | MATCH  |
