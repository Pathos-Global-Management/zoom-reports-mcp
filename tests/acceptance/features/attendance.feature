Feature: Check whether the host attended
  Sales teams compare who was invited with who actually joined the Zoom.
  The host email is the person who ran the meeting.

  @AC-1
  Scenario: The host never joined
    Given a meeting where the host never joined
    When I check attendance for host "alice@example.com"
    Then check_attendance reports the host did not attend
    And the host minutes are 0

  @AC-2
  Scenario: Rejoins are added into total minutes
    Given a meeting with participant rows:
      | user_email           | name  | join_time            | leave_time           | duration | status     |
      | alice@example.com | Alice | 2026-11-01T15:00:00Z | 2026-11-01T15:10:00Z | 600      | in_meeting |
      | alice@example.com | Alice | 2026-11-01T15:12:00Z | 2026-11-01T15:22:00Z | 600      | in_meeting |
    When I check attendance for host "alice@example.com"
    Then the host attended
    And the host minutes are 20
    And the host first joined at "2026-11-01T15:00:00Z"

  @AC-3
  Scenario: The host and the guest overlapped
    Given a meeting with participant rows:
      | user_email            | name  | join_time            | leave_time           | duration | status     |
      | alice@example.com  | Alice | 2026-11-01T15:00:00Z | 2026-11-01T15:30:00Z | 1800     | in_meeting |
      | bob@example.org | Bob   | 2026-11-01T15:10:00Z | 2026-11-01T15:40:00Z | 1800     | in_meeting |
    When I check attendance for host "alice@example.com" and prospect "bob@example.org"
    Then the prospect attended
    And both were present at the same time

  @AC-4
  Scenario: They were on the meeting at different times
    Given a meeting with participant rows:
      | user_email            | name  | join_time            | leave_time           | duration | status     |
      | alice@example.com  | Alice | 2026-11-01T15:00:00Z | 2026-11-01T15:10:00Z | 600      | in_meeting |
      | bob@example.org | Bob   | 2026-11-01T15:10:00Z | 2026-11-01T15:20:00Z | 600      | in_meeting |
    When I check attendance for host "alice@example.com" and prospect "bob@example.org"
    Then both were not present at the same time

  @AC-5
  Scenario: Waiting in the Zoom waiting room is not attendance
    Given a meeting with participant rows:
      | user_email           | name  | join_time            | leave_time           | duration | status          |
      | alice@example.com | Alice | 2026-11-01T15:00:00Z | 2026-11-01T15:20:00Z | 1200     | in_waiting_room |
    When I check attendance for host "alice@example.com"
    Then check_attendance reports the host did not attend

  @AC-6
  Scenario: No prospect email was supplied
    Given a meeting with participant rows:
      | user_email           | name  | join_time            | leave_time           | duration | status     |
      | alice@example.com | Alice | 2026-11-01T15:00:00Z | 2026-11-01T15:15:00Z | 900      | in_meeting |
    When I check attendance for host "alice@example.com"
    Then the host attended
    And the prospect was not checked
