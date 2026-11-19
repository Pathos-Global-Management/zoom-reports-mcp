"""Step definitions for the Gherkin acceptance specs."""

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx
from pytest_bdd import given, parsers, then, when

from tests.support import make_client, run, token_payload
from zoom_reports_mcp.csv_attendance import write_attendance_csv
from zoom_reports_mcp.reports import (
    check_attendance,
    get_meeting_participants,
    list_user_meetings,
    show_rate_summary,
)
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


@dataclass
class World:
    participants: list[dict] = field(default_factory=list)
    pages: list[dict] | None = None
    rate_limit_once: bool = False
    scopes: list[str] = field(default_factory=lambda: [PARTICIPANTS_SCOPE, MEETINGS_SCOPE])
    today: date = date(2026, 11, 19)
    sleeps: list[float] = field(default_factory=list)
    meetings: list[dict] = field(default_factory=list)
    by_uuid: dict[str, list[dict]] | None = None
    meeting_requests: list = field(default_factory=list)
    participant_requests: list = field(default_factory=list)
    result: dict | None = None
    csv_input: Path | None = None
    csv_output: Path | None = None
    csv_rows: list[dict] | None = None
    meeting_status: dict[str, dict] | None = None


def _table(datatable) -> list[dict]:
    raw = list(datatable)
    header = [str(cell) for cell in raw[0]]
    rows = []
    for line in raw[1:]:
        item = {key: str(value) for key, value in zip(header, line)}
        if item.get("duration", "").strip():
            item["duration"] = int(item["duration"])
        rows.append(item)
    return rows


def _install(router, world: World) -> None:
    router.post("https://zoom.us/oauth/token").mock(
        return_value=httpx.Response(200, json=token_payload(world.scopes))
    )

    def participants(request: httpx.Request) -> httpx.Response:
        world.participant_requests.append(request)
        if world.meeting_status is not None:
            for meeting_id, spec in world.meeting_status.items():
                if f"/{meeting_id}/" in request.url.path:
                    return httpx.Response(spec["status"], json=spec["json"])
        if world.by_uuid is not None:
            for uuid, rows in world.by_uuid.items():
                if f"/{uuid}/" in request.url.raw_path.decode() or f"/{uuid}/" in request.url.path:
                    return httpx.Response(200, json={"participants": rows, "next_page_token": ""})
        if world.rate_limit_once and len(world.participant_requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"message": "slow down"})
        if world.pages is not None:
            token = request.url.params.get("next_page_token", "")
            page = world.pages[0] if not token else world.pages[1]
            return httpx.Response(200, json=page)
        return httpx.Response(
            200, json={"participants": world.participants, "next_page_token": ""}
        )

    def meetings(request: httpx.Request) -> httpx.Response:
        world.meeting_requests.append(request)
        return httpx.Response(
            200, json={"meetings": world.meetings, "next_page_token": ""}
        )

    router.get(url__regex=r"/report/meetings/.+/participants").mock(side_effect=participants)
    router.get(url__regex=r"/report/users/.+/meetings").mock(side_effect=meetings)


async def _run(world: World, action):
    async def sleep(seconds: float) -> None:
        world.sleeps.append(seconds)

    async with respx.mock(assert_all_called=False) as router:
        _install(router, world)
        async with make_client(sleep=sleep, today=lambda: world.today) as client:
            world.result = await action(client)


@pytest.fixture
def world() -> World:
    return World()


@given("a meeting where the host never joined")
def host_never_joined(world: World) -> None:
    world.participants = [
        {
            "name": "Bob",
            "user_email": "bob@example.org",
            "join_time": "2026-11-01T15:00:00Z",
            "leave_time": "2026-11-01T15:30:00Z",
            "duration": 1800,
            "status": "in_meeting",
        }
    ]


@given("a meeting with participant rows:")
def participant_rows(world: World, datatable) -> None:
    world.participants = _table(datatable)


@given("the participant report is split across pages")
def split_pages(world: World) -> None:
    world.pages = [
        {
            "next_page_token": "page-2",
            "participants": [
                {
                    "name": "Carol",
                    "user_email": "carol@example.com",
                    "join_time": "2026-11-01T15:00:00Z",
                    "leave_time": "2026-11-01T15:05:00Z",
                    "duration": 300,
                    "status": "in_meeting",
                }
            ],
        },
        {
            "next_page_token": "",
            "participants": [
                {
                    "name": "Dave",
                    "user_email": "dave@example.org",
                    "join_time": "2026-11-01T15:06:00Z",
                    "leave_time": "2026-11-01T15:10:00Z",
                    "duration": 240,
                    "status": "in_meeting",
                }
            ],
        },
    ]


@given("a participant report for one meeting")
def one_meeting(world: World) -> None:
    world.participants = [
        {
            "name": "Alice",
            "user_email": "alice@example.com",
            "join_time": "2026-11-01T15:00:00Z",
            "leave_time": "2026-11-01T15:10:00Z",
            "duration": 600,
            "status": "in_meeting",
        }
    ]


@given("meeting reports are available")
def reports_available(world: World) -> None:
    world.meetings = []


@given(parsers.parse('today is "{today}"'))
def set_today(world: World, today: str) -> None:
    world.today = date.fromisoformat(today)


@given("the token only has the meeting participant report scope")
def only_participant_scope(world: World) -> None:
    world.scopes = [PARTICIPANTS_SCOPE]


@given("the participant report is rate limited once and then succeeds")
def rate_limited_once(world: World) -> None:
    world.rate_limit_once = True
    world.participants = [
        {
            "name": "Alice",
            "user_email": "alice@example.com",
            "join_time": "2026-11-01T15:00:00Z",
            "leave_time": "2026-11-01T15:10:00Z",
            "duration": 600,
            "status": "in_meeting",
        }
    ]


@given("two past meetings for the host")
def two_meetings(world: World) -> None:
    world.meetings = [
        {
            "uuid": "intro-call",
            "id": 101,
            "topic": "Intro",
            "start_time": "2026-11-02T15:00:00Z",
            "user_email": "alice@example.com",
        },
        {
            "uuid": "solo-call",
            "id": 102,
            "topic": "Solo",
            "start_time": "2026-11-03T15:00:00Z",
            "user_email": "alice@example.com",
        },
    ]
    host = {
        "name": "Alice",
        "user_email": "alice@example.com",
        "join_time": "2026-11-02T15:00:00Z",
        "leave_time": "2026-11-02T15:30:00Z",
        "duration": 1800,
        "status": "in_meeting",
    }
    prospect = {
        "name": "Bob",
        "user_email": "bob@example.org",
        "join_time": "2026-11-02T15:05:00Z",
        "leave_time": "2026-11-02T15:25:00Z",
        "duration": 1200,
        "status": "in_meeting",
    }
    world.by_uuid = {"intro-call": [host, prospect], "solo-call": [host]}


@given("a meetings CSV where the host never joined")
def csv_host_absent(world: World, tmp_path: Path) -> None:
    world.csv_input = tmp_path / "meetings.csv"
    world.csv_output = tmp_path / "attendance.csv"
    world.csv_input.write_text(
        "meeting_id,host_email,prospect_email,deal_id\n"
        "555,alice@example.com,bob@example.org,D-1\n",
        encoding="utf-8",
    )
    world.participants = [
        {
            "name": "Bob",
            "user_email": "bob@example.org",
            "join_time": "2026-11-01T15:00:00Z",
            "leave_time": "2026-11-01T15:20:00Z",
            "duration": 1200,
            "status": "in_meeting",
        }
    ]


@given("a meetings CSV where the second meeting cannot be found")
def csv_second_missing(world: World, tmp_path: Path) -> None:
    world.csv_input = tmp_path / "meetings.csv"
    world.csv_output = tmp_path / "attendance.csv"
    world.csv_input.write_text(
        "meeting_id,host_email,deal_id\n"
        "111,alice@example.com,D-1\n"
        "222,alice@example.com,D-2\n",
        encoding="utf-8",
    )
    world.meeting_status = {
        "111": {
            "status": 200,
            "json": {
                "participants": [
                    {
                        "name": "Alice",
                        "user_email": "alice@example.com",
                        "join_time": "2026-11-01T15:00:00Z",
                        "leave_time": "2026-11-01T15:10:00Z",
                        "duration": 600,
                        "status": "in_meeting",
                    }
                ],
                "next_page_token": "",
            },
        },
        "222": {
            "status": 404,
            "json": {"code": 3001, "message": "Meeting does not exist: 222."},
        },
    }


@when(parsers.parse('I check attendance for host "{host}"'))
def when_host(world: World, host: str) -> None:
    run(_run(world, lambda client: check_attendance(client, "1001", host, None)))


@when(parsers.parse('I check attendance for host "{host}" and prospect "{prospect}"'))
def when_both(world: World, host: str, prospect: str) -> None:
    run(_run(world, lambda client: check_attendance(client, "1001", host, prospect)))


@when(parsers.parse('I get meeting participants for "{meeting_id}"'))
def when_participants(world: World, meeting_id: str) -> None:
    run(_run(world, lambda client: get_meeting_participants(client, meeting_id)))


@when(parsers.parse('I list meetings for "{email}" from "{start}" to "{end}"'))
def when_list(world: World, email: str, start: str, end: str) -> None:
    run(_run(world, lambda client: list_user_meetings(client, email, start, end)))


@when(parsers.parse('I show the rate summary for "{email}" from "{start}" to "{end}"'))
def when_summary(world: World, email: str, start: str, end: str) -> None:
    run(_run(world, lambda client: show_rate_summary(client, email, start, end)))


@when("I run the attendance command")
def when_csv(world: World) -> None:
    async def action(client):
        assert world.csv_input is not None
        assert world.csv_output is not None
        await write_attendance_csv(client, world.csv_input, world.csv_output)
        return {"ok": True}

    run(_run(world, action))
    assert world.csv_output is not None
    with world.csv_output.open(newline="", encoding="utf-8") as handle:
        world.csv_rows = list(csv.DictReader(handle))


@then("check_attendance reports the host did not attend")
def host_absent(world: World) -> None:
    assert world.result is not None
    assert world.result["ok"] is True
    assert world.result["host_attended"] is False


@then(parsers.parse("the host minutes are {minutes:g}"))
def host_minutes(world: World, minutes: float) -> None:
    assert world.result is not None
    assert world.result["host_minutes"] == minutes


@then("the host attended")
def host_attended(world: World) -> None:
    assert world.result is not None
    assert world.result["host_attended"] is True


@then(parsers.parse('the host first joined at "{stamp}"'))
def first_join(world: World, stamp: str) -> None:
    assert world.result is not None
    assert world.result["host_first_join_time"] == stamp


@then("the prospect attended")
def prospect_attended(world: World) -> None:
    assert world.result is not None
    assert world.result["prospect_attended"] is True


@then("both were present at the same time")
def overlapped(world: World) -> None:
    assert world.result is not None
    assert world.result["both_present_at_same_time"] is True


@then("both were not present at the same time")
def no_overlap(world: World) -> None:
    assert world.result is not None
    assert world.result["both_present_at_same_time"] is False


@then("the prospect was not checked")
def prospect_skipped(world: World) -> None:
    assert world.result is not None
    assert world.result["prospect_attended"] is None
    assert world.result["prospect_minutes"] is None
    assert world.result["both_present_at_same_time"] is None


@then("the participants from every page are returned")
def all_pages(world: World) -> None:
    assert world.result is not None
    assert [row["name"] for row in world.result["participants"]] == ["Carol", "Dave"]
    assert len(world.participant_requests) == 2
    assert all(request.url.params["page_size"] == "300" for request in world.participant_requests)
    assert world.participant_requests[1].url.params["next_page_token"] == "page-2"


@then("the Zoom request double-encodes that UUID")
def double_encoded(world: World) -> None:
    raw = world.participant_requests[0].url.raw_path.decode()
    assert "%252FajXp112QmuoKj4854875%253D%253D" in raw


@then("Zoom is asked for each calendar month separately")
def monthly_chunks(world: World) -> None:
    ranges = [
        (request.url.params["from"], request.url.params["to"])
        for request in world.meeting_requests
    ]
    assert ranges == [
        ("2026-09-15", "2026-09-30"),
        ("2026-10-01", "2026-10-31"),
        ("2026-11-01", "2026-11-02"),
    ]


@then("the result explains the 6 month lookback limit")
def lookback(world: World) -> None:
    assert world.result is not None
    assert world.result["ok"] is False
    assert world.result["error"] == "lookback"
    assert "6 months" in world.result["message"]
    assert "2026-05-19" in world.result["message"]


@then("Zoom was not asked for meetings")
def no_meeting_calls(world: World) -> None:
    assert world.meeting_requests == []


@then(parsers.parse('the result names the missing scope "{scope}"'))
def missing_scope(world: World, scope: str) -> None:
    assert world.result is not None
    assert world.result["error"] == "missing_scope"
    assert scope in world.result["message"]
    assert MEETINGS_SCOPE == scope or scope in world.result["message"]


@then("the participants are returned after waiting")
def after_wait(world: World) -> None:
    assert world.result is not None
    assert world.result["ok"] is True
    assert world.result["participant_count"] == 1
    assert world.sleeps == [2.0]


@then("the summary counts 1 meeting attended with another participant")
def summary_count(world: World) -> None:
    assert world.result is not None
    assert world.result["ok"] is True
    assert world.result["meetings_host_attended_with_other"] == 1


@then("the CSV reports the host did not attend")
def csv_not_attended(world: World) -> None:
    assert world.csv_rows is not None
    assert world.csv_rows[0]["host_attended"] == "false"
    assert world.csv_rows[0]["host_minutes"] == "0.00"


@then("the error column is empty")
def csv_error_empty(world: World) -> None:
    assert world.csv_rows is not None
    assert world.csv_rows[0]["error"] == ""


@then("both rows are in the output")
def csv_both_rows(world: World) -> None:
    assert world.csv_rows is not None
    assert [row["meeting_id"] for row in world.csv_rows] == ["111", "222"]
    assert world.csv_rows[0]["host_attended"] == "true"


@then("the second row carries the error")
def csv_second_error(world: World) -> None:
    assert world.csv_rows is not None
    assert world.csv_rows[0]["error"] == ""
    assert "222" in world.csv_rows[1]["error"]
    assert world.csv_rows[1]["host_attended"] == ""
