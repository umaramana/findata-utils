# Contract for docs/CARD-check-extractor-speed.md, "Payee from an uploaded lookup" (17 Dec 2026).
# Written before the code (IMP). All names are invented (ACME, KLMN).
#
# The check page never reads or writes the Tagger's lookups folder (data safety).
# Payees come only from files the user uploads: the contractor lookup the Statement
# Extractor downloads and a Tagger lookup (CSV or XLSX). Saving typed corrections is
# dropped for now (17 Dec: the correcting interface is too clunky to use).
# COGS rows and Independent Contractor rows are payees; Rent etc. are not.
# Blank tag (17 Dec): an uploaded row with no tag is a payee too (vendor not yet tagged).
#
# Surname fix (17 Dec): a match counts only if the lookup name's FIRST word,
# allowing OCR misspelling, is in the strip. A person needs the first name, not
# just the surname; a company needs its leading word. Found on a real run where
# other people with the same surname were all given one contractor's name.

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

  Scenario: A vendor with a blank tag in the uploaded lookup is a payee
    Given an uploaded lookup "untagged_lookup.csv" with
      | vendor_name  | tag |
      | KLMN Roofing |     |
    And the payee strip reads "KLMN Rofing"
    When the check is matched against the uploaded files
    Then the Payee is "KLMN Roofing"

  Scenario: A vendor tagged Rent is still not a payee
    Given the payee strip reads "ACME Rentals"
    When the check is matched against the uploaded files
    Then the Payee is blank
    And the Flag says "type payee"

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

  Scenario: Same surname with a different first name is not that person
    Given an uploaded lookup "people.csv" with
      | vendor_name | tag                    |
      | Andy Kalmar | Independent Contractor |
    And the payee strip reads "Wilber Kalmar"
    When the check is matched against the uploaded files
    Then the Payee is blank
    And the Flag says "type payee"

  Scenario: A surname alone, with amount junk, is not a match
    Given an uploaded lookup "people.csv" with
      | vendor_name | tag                    |
      | Andy Kalmar | Independent Contractor |
    And the payee strip reads "Kalmar 15 73200"
    When the check is matched against the uploaded files
    Then the Payee is blank
    And the Flag says "type payee"

  Scenario: A misread first name with amount junk still matches the person
    Given an uploaded lookup "people.csv" with
      | vendor_name | tag                    |
      | Andy Kalmar | Independent Contractor |
    And the payee strip reads "To The Amdy Kalmar 15 9350"
    When the check is matched against the uploaded files
    Then the Payee is "Andy Kalmar"

  Scenario: Two people with one surname are told apart by the first name
    Given an uploaded lookup "people.csv" with
      | vendor_name  | tag                    |
      | Andy Kalmar  | Independent Contractor |
      | Benny Kalmar | Independent Contractor |
    And the payee strip reads "Benny Kalmer 1"
    When the check is matched against the uploaded files
    Then the Payee is "Benny Kalmar"

  Scenario: A company still matches on its leading word
    Given an uploaded lookup "firms.csv" with
      | vendor_name      | tag                    |
      | KLMN Stone Works | Independent Contractor |
    And the payee strip reads "* KLMN 1,380"
    When the check is matched against the uploaded files
    Then the Payee is "KLMN Stone Works"
