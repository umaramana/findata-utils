# Contract for docs/CARD-contractor-lookup.md (15 Dec 2026). Written before the code (IMP).
# Step code: stock_processor/test_contract_contractor_lookup.py. All names are invented.

Feature: Contractor lookup from bank statements

  Scenario: Two Zelle payments and a check to one person give one lookup row
    Given the statement rows
      | description                                          | amount  |
      | Zelle Payment To ACME Supply Ref 123 Conf KLMN7788AB | -500.00 |
      | Zelle Payment To ACME SUPPLY Ref 456 Conf KLMN9911CD | -300.00 |
      | Check #1043                                          | -200.00 |
    And the check register has 1043 paid to "Acme Supply" for 200.00
    When the contractor lookup is built
    Then it has one row "ACME Supply", 3 payments, total 1000.00, rails "Zelle, check"
    And its subcategory is "Contract Labor – ACME Supply"

  Scenario: Card purchases, transfers and ACH are not contractors
    Given the statement rows "Card Purchase 03/02 ACME HARDWARE", "Online Transfer to CHK 1234" and "ORIG CO NAME:KLMN POWER"
    When the contractor lookup is built
    Then it is empty

  Scenario: Near-duplicate names are flagged, not merged
    Given Zelle payments to "J Smith" and "John Smith"
    When the contractor lookup is built
    Then there are two rows and "J Smith" shows "Possible duplicate of: John Smith"

  Scenario: A Zelle memo after "for" is not part of the name
    Given the statement rows
      | description                                                  | amount  |
      | Zelle payment to ACME BUILDERS for "XXXX tile"; Conf# a1b2c3 | -400.00 |
      | Zelle payment to KLMN For Labor Conf# d4e5f6                 | -250.00 |
      | Zelle payment to JOSE Conf# g7h8i9                           | -100.00 |
    When the contractor lookup is built
    Then the names are "ACME BUILDERS", "KLMN" and "JOSE"

  # ── A download, never a write (17 Dec 2026) ─────────────────────────────────
  # Data safety: the Statement Extractor never writes to the Tagger's lookups folder.
  # The preparer downloads {client}_lookup.csv and uploads it on the Check Extractor.

  Scenario: The contractor lookup is downloaded and nothing is written to the lookups folder
    Given Zelle payments to "ACME Tile" and "KLMN Labor"
    When the contractor lookup is built
    And the lookup is downloaded
    Then the download has rows "ACME Tile" tagged "Independent Contractor" and "KLMN Labor" tagged "Independent Contractor"
    And the lookups folder is unchanged
