# Contract for docs/CARD-check-extractor-speed.md, "Payee from an uploaded lookup" (17 Dec 2026).
# Written before the code (IMP). All names are invented (ACME, KLMN).
#
# The check page never reads or writes the Tagger's lookups folder (data safety).
# Payees come only from files the user uploads: the contractor lookup the Statement
# Extractor downloads and a Tagger lookup (CSV or XLSX). Saving typed corrections is
# dropped for now (17 Dec: the correcting interface is too clunky to use).
# COGS rows and Independent Contractor rows are payees; Rent etc. are not.

Feature: Check payee comes from uploaded lookup files

  Background:
    Given an uploaded lookup "acme_lookup.csv" with
      | vendor_name   | tag                    |
      | ACME Plumbing | Independent Contractor |
      | ACME Rentals  | Rent                   |

  Scenario: A contractor in the uploaded lookup is a known payee
    Given the payee strip reads "ACME Plumbing"
    When the check is matched against the uploaded files
    Then the Payee is "ACME Plumbing"
    And the Flag does not mention the payee

  Scenario: A misread contractor name is matched to the lookup spelling
    Given the payee strip reads "ACME Plumbng"
    When the check is matched against the uploaded files
    Then the Payee is "ACME Plumbing"
    And Payee (OCR) is "ACME Plumbng"

  Scenario: A COGS vendor from a second uploaded lookup is also a payee
    Given an uploaded lookup "tagger_lookup.csv" with
      | vendor_name | tag  |
      | KLMN Supply | COGS |
    And the payee strip reads "KLMN Suply"
    When the check is matched against the uploaded files
    Then the Payee is "KLMN Supply"

  Scenario: A read that matches nobody is never put in the Payee column
    Given the payee strip reads "Pay ot thr ordr ofsdk 4412"
    When the check is matched against the uploaded files
    Then the Payee is blank
    And Payee (OCR) is "Pay ot thr ordr ofsdk 4412"
    And the Flag says "type payee"

  Scenario: With nothing uploaded the payee is typed, even if the lookups folder has the name
    Given nothing is uploaded
    And the lookups folder has client "acme_test" with vendor "ACME Plumbing" tagged "Independent Contractor"
    And the payee strip reads "ACME Plumbing"
    When the check is matched against the uploaded files
    Then the Payee is blank
    And the Flag says "type payee"

  Scenario: The Check Extractor page does not use the lookups folder
    Then the Check Extractor page has no client picker and does not load or save lookups by client
