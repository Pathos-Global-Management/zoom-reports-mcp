import csv

import httpx
import pytest
import respx

from tests.support import make_client, participant, run, token_payload
from zoom_reports_mcp.cli import main
from zoom_reports_mcp.csv_attendance import write_attendance_csv
from zoom_reports_mcp.errors import ZoomReportsError
from zoom_reports_mcp.scopes import PARTICIPANTS_SCOPE


def _write_input(path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_attendance_csv_adds_columns_and_keeps_going_after_a_row_error(tmp_path):
    source = tmp_path / "meetings.csv"
    _write_input(
        source,
        "deal_id,meeting_id,host_email,prospect_email,owner\n"
        "D-1,111,alice@example.com,bob@example.org,team-a\n"
        "D-2,222,alice@example.com,,team-a\n"
        "D-3,,alice@example.com,bob@example.org,team-a\n",
    )
    output = tmp_path / "attendance.csv"

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(200, json=token_payload([PARTICIPANTS_SCOPE]))
            )

            def side(request: httpx.Request) -> httpx.Response:
                if "/222/" in request.url.path:
                    return httpx.Response(
                        404, json={"code": 3001, "message": "Meeting does not exist: 222."}
                    )
                return httpx.Response(
                    200,
                    json={
                        "participants": [
                            participant(duration=1800),
                            participant(
                                name="Bob",
                                user_email="bob@example.org",
                                join_time="2026-11-01T15:05:00Z",
                                leave_time="2026-11-01T15:25:00Z",
                                duration=1200,
                            ),
                        ],
                        "next_page_token": "",
                    },
                )

            router.get(url__regex=r".*/participants").mock(side_effect=side)
            async with make_client() as client:
                summary = await write_attendance_csv(client, source, output)
        assert summary.rows == 3
        assert summary.host_attended == 1
        assert summary.errors == 2

    run(scenario())
    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0])[:4] == ["meeting_id", "host_email", "prospect_email", "deal_id"]
    assert "owner" in rows[0]
    assert rows[0]["host_attended"] == "true"
    assert rows[0]["host_minutes"] == "30.00"
    assert rows[0]["prospect_attended"] == "true"
    assert rows[0]["prospect_minutes"] == "20.00"
    assert rows[0]["overlap"] == "true"
    assert rows[0]["error"] == ""
    assert rows[0]["owner"] == "team-a"
    assert rows[1]["host_attended"] == ""
    assert "222" in rows[1]["error"]
    assert rows[1]["overlap"] == ""
    assert rows[2]["error"] == "Each row needs meeting_id and host_email."


def test_missing_scope_fills_the_rest_of_the_file_without_more_calls(tmp_path):
    source = tmp_path / "meetings.csv"
    _write_input(
        source,
        "meeting_id,host_email\n111,alice@example.com\n222,alice@example.com\n",
    )
    output = tmp_path / "attendance.csv"

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            token_route = router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(200, json=token_payload([]))
            )
            participants = router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(200, json={"participants": [], "next_page_token": ""})
            )
            async with make_client() as client:
                summary = await write_attendance_csv(client, source, output)
            assert token_route.call_count == 1
            assert participants.call_count == 0
        assert summary.errors == 2

    run(scenario())
    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["error"] == rows[1]["error"]
    assert "report:read:list_meeting_participants:admin" in rows[0]["error"]
    assert rows[0]["host_attended"] == ""


def test_csv_command_reports_missing_credentials(monkeypatch, capsys, tmp_path):
    for name in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    code = main(
        [
            "attendance",
            "--input",
            str(tmp_path / "meetings.csv"),
            "--output",
            str(tmp_path / "out.csv"),
        ]
    )
    assert code == 1
    assert "ZOOM_ACCOUNT_ID" in capsys.readouterr().err


def test_bad_header_is_an_error(tmp_path):
    source = tmp_path / "meetings.csv"
    _write_input(source, "topic,when\nIntro,Monday\n")

    async def scenario():
        async with make_client() as client:
            try:
                await write_attendance_csv(client, source, tmp_path / "out.csv")
            except ZoomReportsError as exc:
                assert exc.kind == "invalid_input"
                assert "meeting_id" in str(exc)
                return
        raise AssertionError("expected an input error")

    run(scenario())


def test_help_mentions_the_csv_command(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert "attendance" in text
    assert "host" in text.lower()
    assert "reps" not in text.lower()
