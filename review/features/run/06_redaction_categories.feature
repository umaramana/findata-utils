# Fix 3 of "Six fixes from real runs" (19 Dec 2026). BUILT.
# The Step 0 redaction table's Detail column shows categories and counts only (NAME=n, ADDRESS=n,
# SSN=n, ...), never the matched text. A name or address the user entered is its own pattern label,
# so today the entered text itself is printed. Rule: an entered entry with a digit is ADDRESS, without
# one NAME; a numbered label is its category ("SSN#1 last-4" -> SSN, "DOB#2" -> DOB); a fixed label
# (SSN, EIN, ADDRESS, ...) stays as it is. Counts of one category are added up, in order of first
# appearance. "STILL PRESENT" entries keep their place ("p1", "p2-ocr", "meta") with the category.
# Marks: @new = new obligation, red until built
# Documents are synthetic text PDFs made by the test. Names and addresses are invented.

Feature: The redaction table shows categories, never matched text

  Background:
    Given the return has wages 115000 and federal withholding 18000

  @new
  Scenario: Counts are shown by category
    Given the documents "a_acme_w2.pdf"
    And the redaction of "a_acme_w2.pdf" counts "Jane Q Sample" 2 times
    And the redaction of "a_acme_w2.pdf" counts "12 Elm Street Springfield" 1 times
    And the redaction of "a_acme_w2.pdf" counts "SSN#1" 1 times
    And the redaction of "a_acme_w2.pdf" counts "SSN#1 last-4" 1 times
    And the redaction of "a_acme_w2.pdf" counts "ADDRESS" 2 times
    And the redaction of "a_acme_w2.pdf" counts "EIN" 1 times
    When run.py runs with --mode api
    Then the redaction table shows "NAME=2, ADDRESS=3, SSN=2, EIN=1" for "a_acme_w2.pdf"
    And the report does not contain "Jane"
    And the report does not contain "Elm Street"

  @new
  Scenario: Text still present is shown by category and place
    Given the documents "a_acme_w2.pdf"
    And the redaction of "a_acme_w2.pdf" still finds "p1:Jane Q Sample, p2-ocr:12 Elm Street Springfield, meta:SSN#1"
    When run.py runs with --mode api
    Then the redaction table shows "no matches | STILL PRESENT: p1:NAME, p2-ocr:ADDRESS, meta:SSN" for "a_acme_w2.pdf"
    And the report does not contain "Jane"
    And the report does not contain "Elm Street"
