from datetime import date

import httpx
import respx

from tests.support import make_client, run, token_payload
from zoom_reports_mcp.dates import earliest_report_date, month_chunks
from zoom_reports_mcp.reports import list_user_meetings
from zoom_reports_mcp.scopes import MEETINGS_SCOPE


def test_month_chunks_follow_calendar_months():
    assert month_chunks(date(2026, 9, 15), date(2026, 11, 2)) == [
        (date(2026, 9, 15), date(2026, 9, 30)),
        (date(2026, 10, 1), date(2026, 10, 31)),
        (date(2026, 11, 1), date(2026, 11, 2)),
    ]
    assert month_chunks(date(2026, 11, 3), date(2026, 11, 3)) == [
        (date(2026, 11, 3), date(2026, 11, 3))
    ]


def test_six_month_boundary():
    assert earliest_report_date(date(2026, 11, 19)) == date(2026, 5, 19)


def test_lookback_and_future_end_are_enforced_on_the_wire():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            token_route = router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(200, json=token_payload([MEETINGS_SCOPE]))
            )
            meetings = router.get(url__regex=r".*/meetings").mock(
                return_value=httpx.Response(200, json={"meetings": [], "next_page_token": ""})
            )
            async with make_client() as client:
                too_old = await list_user_meetings(
                    client, "alice@example.com", "2026-05-18", "2026-05-20"
                )
                assert too_old["ok"] is False
                assert too_old["error"] == "lookback"
                assert "2026-05-19" in too_old["message"]
                assert meetings.call_count == 0
                assert token_route.call_count == 0

                allowed = await list_user_meetings(
                    client, "alice@example.com", "2026-05-19", "2026-05-19"
                )
                assert allowed["ok"] is True
                assert meetings.call_count == 1

                future = await list_user_meetings(
                    client, "alice@example.com", "2026-11-01", "2026-12-15"
                )
            assert future["to_date"] == "2026-11-19"
            assert future["to_date_clamped"] is True
            ranges = [
                (call.request.url.params["from"], call.request.url.params["to"])
                for call in meetings.calls
            ]
            assert ("2026-05-19", "2026-05-19") in ranges
            assert ("2026-11-01", "2026-11-19") in ranges
            assert all(end <= "2026-11-19" for _, end in ranges)

    run(scenario())
