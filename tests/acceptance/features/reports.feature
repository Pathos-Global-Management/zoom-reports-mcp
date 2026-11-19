Feature: Read Zoom meeting reports

  @AC-7
  Scenario: Participant pages are combined
    Given the participant report is split across pages
    When I get meeting participants for "123456789"
    Then the participants from every page are returned

  @AC-8
  Scenario: A meeting UUID that starts with a slash is double-encoded
    Given a participant report for one meeting
    When I get meeting participants for "/ajXp112QmuoKj4854875=="
    Then the Zoom request double-encodes that UUID

  @AC-9
  Scenario: A range longer than a month is requested in monthly chunks
    Given meeting reports are available
    When I list meetings for "alice@example.com" from "2026-09-15" to "2026-11-02"
    Then Zoom is asked for each calendar month separately

  @AC-10
  Scenario: Dates older than six months are refused
    Given today is "2026-11-19"
    When I list meetings for "alice@example.com" from "2026-05-18" to "2026-05-20"
    Then the result explains the 6 month lookback limit
    And Zoom was not asked for meetings

  @AC-11
  Scenario: The list-meetings scope is not on the token
    Given the token only has the meeting participant report scope
    When I list meetings for "alice@example.com" from "2026-11-01" to "2026-11-15"
    Then the result names the missing scope "report:read:user:admin"
    And Zoom was not asked for meetings
