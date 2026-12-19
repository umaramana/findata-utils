# BUILT. (19 Dec 2026, fix 6 of "Six fixes from real runs") - W-2 box 17 state comes back as its 2-letter code.
# Ollama and the API client are fakes; the page text layer is faked as word tokens. Names are invented (ACME).

Feature: Box 17 state is the 2-letter code on both routes
  A real run returned box 17 state as printed ("New York") on one W-2 and as a code ("NC") on another.
  The state is still checked against the page as printed, then given as its 2-letter postal code.

  Scenario Outline: A state name found on the page comes back as its code, locally and through the API
    Given a text page reading "17 <printed> 3,100.00"
    And the model answers box_17_state_income_tax = [{"state": "<answer>", "amount": "3,100.00"}]
    When "acme_w2.pdf" is extracted <route>
    Then field box_17_state_income_tax is [{"state": "<code>", "amount": 3100.0}]
    And field box_17_state_income_tax has confidence "verified"

    Examples:
      | printed              | answer               | code | route             |
      | New York             | New York             | NY   | locally           |
      | New York             | New York             | NY   | through the API   |
      | NEW YORK             | NEW YORK             | NY   | locally           |
      | NEW YORK             | NEW YORK             | NY   | through the API   |
      | District of Columbia | District of Columbia | DC   | locally           |
      | Puerto Rico          | Puerto Rico          | PR   | through the API   |
      | NC                   | NC                   | NC   | locally           |
      | nc                   | nc                   | NC   | through the API   |

  Scenario: Two states on one W-2 both come back as codes
    Given a text page reading "17 New York 3,100.00 New Jersey 420.00"
    And the model answers box_17_state_income_tax = [{"state": "New York", "amount": "3,100.00"}, {"state": "New Jersey", "amount": "420.00"}]
    When "acme_w2.pdf" is extracted locally
    Then field box_17_state_income_tax is [{"state": "NY", "amount": 3100.0}, {"state": "NJ", "amount": 420.0}]

  Scenario: Text that is not a state is kept as printed
    # never guessed: an unknown name stays visible for the reviewer
    Given a text page reading "17 Ontario 3,100.00"
    And the model answers box_17_state_income_tax = [{"state": "Ontario", "amount": "3,100.00"}]
    When "acme_w2.pdf" is extracted locally
    Then field box_17_state_income_tax is [{"state": "Ontario", "amount": 3100.0}]

  Scenario: A state not on the page is still rejected before it is turned into a code
    Given a text page reading "17 New York 3,100.00"
    And the model answers box_17_state_income_tax = [{"state": "New Jersey", "amount": "3,100.00"}]
    When "acme_w2.pdf" is extracted through the API
    Then field box_17_state_income_tax is []
    And the verification failures are "box_17_state_income_tax"
