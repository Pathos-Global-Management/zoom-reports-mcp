Feature: Attendance CSV for people who are not using MCP

  @AC-14
  Scenario: A spreadsheet row whose host never joined
    Given a meetings CSV where the host never joined
    When I run the attendance command
    Then the CSV reports the host did not attend
    And the error column is empty

  @AC-15
  Scenario: One bad row does not stop the file
    Given a meetings CSV where the second meeting cannot be found
    When I run the attendance command
    Then both rows are in the output
    And the second row carries the error
