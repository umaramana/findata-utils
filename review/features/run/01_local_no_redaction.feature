# APPROVED (18 Dec 2026) - BUILT. Item 3 of check 4 v0.1.
# Marks: @new = new obligation, red until built | @keep = pins current behaviour
# run.py is called with synthetic text PDFs; redact.redact_folder, extract_local and extract_api are
# fakes that record their calls. Names are invented (ACME, KLMN).

Feature: --mode local skips redaction (Step 0)
  Local mode reads the documents on this machine only, so redaction adds time and nothing else.
  API mode still redacts every document before anything is sent.

  Background:
    Given the documents "acme_w2.pdf, klmn_1099-int.pdf"

  @new
  Scenario: Local mode never calls the redactor
    # why: item 3 - nothing leaves the machine in local mode
    When run.py runs with --mode local
    Then redact.redact_folder is not called
    And the output folder has no "redacted" folder
    And the console has no "Step 0" line
    And the report is written

  @new
  Scenario: Local mode reads the original documents
    When run.py runs with --mode local
    Then extract_local is called with the original "acme_w2.pdf" and "klmn_1099-int.pdf" from --docs

  @new
  Scenario: Local mode needs no --names or --ssns
    # why: those exist only for the redactor
    When run.py runs with --mode local and no --names and no --ssns
    Then the run does not stop with an error
    And the report is written

  @keep
  Scenario Outline: API and both modes still redact first
    # why: item 3 - API mode unchanged
    When run.py runs with --mode <mode>
    Then redact.redact_folder is called once, before any extraction
    And extract_api is given the redacted result for each document

    Examples:
      | mode |
      | api  |
      | both |
