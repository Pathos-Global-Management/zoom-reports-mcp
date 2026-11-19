import httpx
import respx

from tests.support import make_client, participant, run, token_payload
from zoom_reports_mcp.reports import get_meeting_participants
from zoom_reports_mcp.scopes import PARTICIPANTS_SCOPE


def test_participant_pages_are_combined_and_request_page_size_300():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )

            def side(request: httpx.Request) -> httpx.Response:
                assert request.url.params["page_size"] == "300"
                token = request.url.params.get("next_page_token", "")
                if not token:
                    return httpx.Response(
                        200,
                        json={
                            "next_page_token": "page-2",
                            "participants": [participant(name="Carol")],
                        },
                    )
                assert token == "page-2"
                return httpx.Response(
                    200,
                    json={
                        "next_page_token": "",
                        "participants": [participant(name="Dave", user_email="dave@example.org")],
                    },
                )

            route = router.get(url__regex=r".*/participants").mock(side_effect=side)
            async with make_client() as client:
                result = await get_meeting_participants(client, "123456789")
            assert route.call_count == 2
            assert result["ok"] is True
            assert [row["name"] for row in result["participants"]] == ["Carol", "Dave"]
            assert set(result["participants"][0]) == {
                "name",
                "user_email",
                "join_time",
                "leave_time",
                "duration",
                "status",
            }

    run(scenario())


def test_repeated_page_token_stops_instead_of_looping():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "next_page_token": "again",
                        "participants": [participant()],
                    },
                )
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, "123")
            assert result["ok"] is False
            assert "next_page_token" in result["message"]

    run(scenario())
