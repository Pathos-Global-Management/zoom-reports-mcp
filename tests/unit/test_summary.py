import httpx
import respx

from tests.support import make_client, participant, run, token_payload
from zoom_reports_mcp.reports import show_rate_summary
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


def test_summary_counts_only_meetings_attended_with_someone_else():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE, MEETINGS_SCOPE])
                )
            )
            router.get(url__regex=r"/report/users/.+/meetings").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "meetings": [
                            {"uuid": "together", "id": 1, "topic": "Intro", "start_time": "2026-11-02T15:00:00Z"},
                            {"uuid": "alone", "id": 2, "topic": "Waiting", "start_time": "2026-11-03T15:00:00Z"},
                        ],
                        "next_page_token": "",
                    },
                )
            )

            def side(request: httpx.Request) -> httpx.Response:
                if request.url.path.endswith("/together/participants"):
                    rows = [
                        participant(duration=900),
                        participant(name="Bob", user_email="bob@example.org", duration=900),
                    ]
                else:
                    rows = [
                        participant(duration=600),
                        participant(
                            name="Bob",
                            user_email="bob@example.org",
                            status="in_waiting_room",
                            duration=600,
                        ),
                    ]
                return httpx.Response(200, json={"participants": rows, "next_page_token": ""})

            router.get(url__regex=r"/report/meetings/.+/participants").mock(side_effect=side)
            async with make_client() as client:
                result = await show_rate_summary(
                    client, "alice@example.com", "2026-11-01", "2026-11-15"
                )
            assert result["ok"] is True
            assert result["meetings_found"] == 2
            assert result["meetings_host_attended_with_other"] == 1
            by_uuid = {row["uuid"]: row for row in result["meetings"]}
            assert by_uuid["together"]["host_minutes"] == 15
            assert by_uuid["together"]["other_participant_count"] == 1
            assert by_uuid["alone"]["host_attended"] is True
            assert by_uuid["alone"]["host_attended_with_other"] is False
            assert by_uuid["alone"]["other_participant_count"] == 0

    run(scenario())
