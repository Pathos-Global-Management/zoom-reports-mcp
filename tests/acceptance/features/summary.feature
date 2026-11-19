Feature: Rate limits and the attendance summary

  @AC-12
  Scenario: A Heavy rate limit response is retried
    Given the participant report is rate limited once and then succeeds
    When I get meeting participants for "123456789"
    Then the participants are returned after waiting

  @AC-13
  Scenario: Count meetings the host attended with someone else
    Given two past meetings for the host
    When I show the rate summary for "alice@example.com" from "2026-11-01" to "2026-11-15"
    Then the summary counts 1 meeting attended with another participant
