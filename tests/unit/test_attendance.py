from zoom_reports_mcp.attendance import assess_attendance


def _row(**overrides):
    row = {
        "name": "Alice",
        "user_email": "alice@example.com",
        "join_time": "2026-11-01T15:00:00Z",
        "leave_time": "2026-11-01T15:30:00Z",
        "duration": 1800,
        "status": "in_meeting",
    }
    row.update(overrides)
    return row


def test_rejoins_sum_minutes_and_keep_the_first_join():
    result = assess_attendance(
        [
            _row(
                join_time="2026-11-01T15:12:00Z",
                leave_time="2026-11-01T15:22:00Z",
                duration=600,
            ),
            _row(
                join_time="2026-11-01T15:00:00Z",
                leave_time="2026-11-01T15:10:00Z",
                duration=600,
            ),
        ],
        "Alice@example.com",
        None,
    )
    assert result["host_attended"] is True
    assert result["host_minutes"] == 20
    assert result["host_first_join_time"] == "2026-11-01T15:00:00Z"
    assert result["prospect_attended"] is None
    assert result["both_present_at_same_time"] is None


def test_overlap_uses_every_rejoin_segment():
    result = assess_attendance(
        [
            _row(
                join_time="2026-11-01T15:00:00Z",
                leave_time="2026-11-01T15:05:00Z",
                duration=300,
            ),
            _row(
                join_time="2026-11-01T15:40:00Z",
                leave_time="2026-11-01T15:50:00Z",
                duration=600,
            ),
            _row(
                name="Bob",
                user_email="bob@example.org",
                join_time="2026-11-01T15:45:00Z",
                leave_time="2026-11-01T15:55:00Z",
                duration=600,
            ),
        ],
        "alice@example.com",
        "bob@example.org",
    )
    assert result["host_attended"] is True
    assert result["prospect_attended"] is True
    assert result["prospect_minutes"] == 10
    assert result["both_present_at_same_time"] is True


def test_touching_endpoints_are_not_the_same_time():
    result = assess_attendance(
        [
            _row(
                join_time="2026-11-01T15:00:00Z",
                leave_time="2026-11-01T15:10:00Z",
                duration=600,
            ),
            _row(
                name="Bob",
                user_email="bob@example.org",
                join_time="2026-11-01T15:10:00Z",
                leave_time="2026-11-01T15:20:00Z",
                duration=600,
            ),
        ],
        "alice@example.com",
        "bob@example.org",
    )
    assert result["both_present_at_same_time"] is False


def test_waiting_room_does_not_count_as_attendance():
    result = assess_attendance(
        [
            _row(status="in_waiting_room", duration=1200),
            _row(
                name="Bob",
                user_email="bob@example.org",
                status="in_meeting",
            ),
        ],
        "alice@example.com",
        "bob@example.org",
    )
    assert result["host_attended"] is False
    assert result["host_minutes"] == 0
    assert result["prospect_attended"] is True
    assert result["both_present_at_same_time"] is False


def test_missing_times_do_not_invent_an_overlap():
    result = assess_attendance(
        [
            _row(join_time="", leave_time="", duration=600),
            _row(
                name="Bob",
                user_email="bob@example.org",
                join_time="",
                leave_time="",
                duration=600,
            ),
        ],
        "alice@example.com",
        "bob@example.org",
    )
    assert result["host_attended"] is True
    assert result["prospect_attended"] is True
    assert result["both_present_at_same_time"] is None


def test_duration_falls_back_to_join_and_leave_when_zoom_omits_it():
    result = assess_attendance(
        [_row(duration=None, join_time="2026-11-01T15:00:00Z", leave_time="2026-11-01T15:03:00Z")],
        "alice@example.com",
        None,
    )
    assert result["host_minutes"] == 3
