# Contract for docs/CARD-wave-csv-lookup.md (16 Dec 2026). Written before the code (IMP).
# CSV text is made up in the Wave column layout Uma gave. All names are invented.

Feature: Wave bank-transactions CSV feeds the Contractor lookup

  Background:
    Given the statement format "Wave transactions CSV"

  Scenario: The header row is found below report-title lines
    Given the CSV
      """
      ACME Roofing LLC
      Account Transactions
      Date Range: 2026-01-01 to 2026-01-31
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      2026-01-01,Starting Balance,,,"5,000.00"
      2026-01-02,Zelle payment to KLMN Builders Conf# A8BCD2EF3,,"1,000.00","4,000.00"
      2026-01-05,ACME BANK MOBILE DEPOSIT,"2,500.00",,"6,500.00"
      """
    When the CSV is parsed
    Then the rows are
      | date       | description                                  | amount   | section            |
      | 2026-01-02 | Zelle payment to KLMN Builders Conf# A8BCD2EF3 | -1000.00 | Withdrawals        |
      | 2026-01-05 | ACME BANK MOBILE DEPOSIT                     | 2500.00  | Deposits & Credits |
    And nothing is unparsed

  Scenario: DEBIT is money out when the balance goes down on DEBIT rows
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      01/02/2026,Zelle payment to KLMN Builders Conf# A8BCD2EF3,$400.00,,"$4,600.00"
      01/05/2026,ACME BANK MOBILE DEPOSIT,,$900.00,"$5,500.00"
      """
    When the CSV is parsed
    Then the rows are
      | date       | description                                  | amount  | section            |
      | 2026-01-02 | Zelle payment to KLMN Builders Conf# A8BCD2EF3 | -400.00 | Withdrawals        |
      | 2026-01-05 | ACME BANK MOBILE DEPOSIT                     | 900.00  | Deposits & Credits |

  Scenario: A CSV with no balances is refused with a clear message
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      2026-01-02,Zelle payment to KLMN Builders Conf# A8BCD2EF3,,1000.00,
      """
    When the CSV is parsed
    Then it fails with a message containing "BALANCE"

  Scenario: Zelle payments go into the Contractor lookup
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      2026-01-01,Starting Balance,,,5000.00
      2026-01-02,Zelle payment to  KLMN Builders Conf# A8BCD2EF3,,1000.00,4000.00
      2026-01-09,Zelle payment to KLMN Builders Conf# Q7RST1UV2,,250.00,3750.00
      """
    When the CSV is parsed and the contractor lookup is built
    Then the lookup has one row "KLMN Builders", 2 payments, total 1250.00, rails "Zelle"

  Scenario: A "check 637" row gets its payee from the check register
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      2026-01-01,Starting Balance,,,5000.00
      2026-01-03,check 637,,1700.00,3300.00
      2026-01-04,CHECK 639,,528.00,2772.00
      """
    And the check register has 637 paid to "ACME Framing" for 1700.00
    When the CSV is parsed and the contractor lookup is built
    Then the "Checks" rows are "ACME Framing" with status "payee filled" and "Check #639" with status "check not in register"
    And the lookup has one row "ACME Framing", 1 payment, total 1700.00, rails "check"

  Scenario: Amount and date shapes are all read
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      "Jan 1, 2026",Starting Balance,,,"1,000.00"
      "Jan 2, 2026",ACME BANK MOBILE DEPOSIT,"$1,000",,"2,000.00"
      2026-01-03,KLMN REFUND,(50.00),,"1,950.00"
      """
    When the CSV is parsed
    Then the rows are
      | date       | description              | amount  | section            |
      | 2026-01-02 | ACME BANK MOBILE DEPOSIT | 1000.00 | Deposits & Credits |
      | 2026-01-03 | KLMN REFUND              | -50.00  | Withdrawals        |

  Scenario: A row whose date can't be read is reported, not dropped
    Given the CSV
      """
      DATE,DESCRIPTION,DEBIT (In Business Currency),CREDIT (In Business Currency),BALANCE (In Business Currency)
      2026-01-01,Starting Balance,,,5000.00
      sometime,Zelle payment to KLMN Builders Conf# A8BCD2EF3,,1000.00,4000.00
      """
    When the CSV is parsed
    Then there are no rows
    And 1 line is unparsed and it contains "KLMN Builders"
