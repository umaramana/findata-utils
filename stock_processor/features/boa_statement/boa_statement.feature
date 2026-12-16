# Contract for docs/CARD-boa-statement.md (16 Dec 2026). Written before the code (IMP).
# Statement text is made up in the BoA layout from the masked dump. All names are invented.

Feature: Bank of America checking statements

  Background:
    Given the statement format "Bank of America checking"

  Scenario: The period is read from "for ... to ..."
    Given a page with "for January 1, 2026 to January 31, 2026"
    When the statement is parsed
    Then the period is 2026-01-01 to 2026-01-31

  Scenario: A row spread over date, description and amount lines
    Given the "Deposits and other credits" section lines
      """
      Date
      Description
      Amount
      01/05/26
      ACME BANK MOBILE 01/05 ########## DEPOSIT *MOBILE
      31,500.00
      01/20/26
      ACME BANK MOBILE 01/21 ########## DEPOSIT *MOBILE
      821.92
      Total deposits and other credits
      $32,321.92
      """
    When the statement is parsed
    Then there are 2 rows in "Deposits & Credits": 2026-01-05 31500.00 and 2026-01-20 821.92
    And "Deposits & Credits" reconciles: printed 32321.92 = extracted 32321.92

  Scenario: A description over two lines is joined into one row
    Given the "Withdrawals and other debits" section lines
      """
      01/06/26
      KLMN PAYROLL DES:ACH PMT ID:X3788 INDN:ACME ROOFING CO ID:##########
      CCD
      -5,500.00
      Total withdrawals and other debits
      -$5,500.00
      """
    When the statement is parsed
    Then there is 1 row in "Withdrawals" with amount -5500.00
    And its description ends with "CCD"

  Scenario: Zelle payments keep the payee for the Contractor lookup
    Given the "Withdrawals and other debits" section lines
      """
      01/02/26
      Zelle payment to  ACME Roofing LLC Conf# A8BCD2EF3
      -1,000.00
      Total withdrawals and other debits
      -$1,000.00
      """
    When the statement is parsed and the contractor lookup is built
    Then the lookup has one row "ACME Roofing LLC", 1 payment, total 1000.00, rails "Zelle"

  Scenario: The card sub-block is rows, its subtotal is not
    Given the "Withdrawals and other debits - continued" section lines
      """
      Card account # XXXX XXXX XXXX 7014
      01/12/26
      CHECKCARD 0111 KLMN SOFTWARE *ACME 8005551234 CA
      RECURRING CKCD 4814 XXXXXXXXXXXX7014 XXXX XXXX XXXX 7014
      -54.09
      01/16/26
      ACME FUEL #2517 01/16 PURCHASE ACME FUEL
      -84.27
      Subtotal for card account # XXXX XXXX XXXX 7014
      -$138.36
      Total withdrawals and other debits
      -$138.36
      """
    When the statement is parsed
    Then there are 2 rows in "Withdrawals" and no row for the subtotal
    And "Withdrawals" reconciles: printed 138.36 = extracted 138.36

  Scenario: The two-column checks table gives one row per check
    Given the "Checks" section lines
      """
      Date
      Check #
      Amount
      Date
      Check #
      Amount
      01/02/26
      637
      -1,700.00
      01/23/26
      753*
      -2,070.00
      01/02/26
      639*
      -528.00
      Total checks
      -$4,298.00
      Total # of checks
      3
      """
    When the statement is parsed
    Then the "Checks" rows are "Check #637" -1700.00 on 2026-01-02, "Check #753" -2070.00 on 2026-01-23 and "Check #639" -528.00 on 2026-01-02
    And "Checks" reconciles: printed 4298.00 = extracted 4298.00

  Scenario: The check register fills a BoA check's payee
    Given a BoA statement with check 637 for -1,700.00
    And the check register has 637 paid to "KLMN Supply" for 1700.00
    When the statement is parsed and the register is applied
    Then check 637's description is "KLMN Supply"

  Scenario: Marketing text after "continued on the next page" is not a row
    Given a withdrawals page that ends with "continued on the next page" followed by 5 lines of marketing text with a "$500+" in them
    When the statement is parsed
    Then no row or unparsed line comes from the marketing text

  Scenario: The account summary balances
    Given the page 1 summary "Beginning balance" $52,757.27, credits 57,321.92, debits -27,580.63, checks -27,333.00, fees -0.00, "Ending balance" $55,165.56
    And the extracted rows add up to those section totals
    When the statement is reconciled
    Then the balance check passes: 52757.27 + 57321.92 - 27580.63 - 27333.00 - 0.00 = 55165.56

  Scenario: Pages with no transactions are skipped
    Given the legal notice page, "Daily ledger balances", the check-image list and a "This page intentionally left blank" page
    When the statement is parsed
    Then they give no rows and no unparsed lines
