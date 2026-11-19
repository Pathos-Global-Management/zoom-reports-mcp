import httpx
import respx

from tests.support import make_client, participants_ok, run, token_payload
from zoom_reports_mcp.reports import get_meeting_participants, list_user_meetings
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


def test_missing_meetings_scope_is_a_friendly_message_and_does_not_call_zoom():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            meetings = router.get(url__regex=r".*/meetings").mock(
                return_value=httpx.Response(200, json={"meetings": [], "next_page_token": ""})
            )
            async with make_client() as client:
                result = await list_user_meetings(
                    client, "alice@example.com", "2026-11-01", "2026-11-15"
                )
            assert result["ok"] is False
            assert result["error"] == "missing_scope"
            assert MEETINGS_SCOPE in result["message"]
            assert "Nothing was changed in Zoom." in result["message"]
            assert meetings.call_count == 0

    run(scenario())


def test_participant_tool_still_works_when_only_the_meetings_scope_is_missing():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            participants = router.get(url__regex=r".*/participants").mock(
                return_value=participants_ok([])
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, "123")
            assert result["ok"] is True
            assert participants.call_count == 1

    run(scenario())


def test_api_scope_error_is_mapped_even_when_the_token_claimed_the_scope():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            token_route = router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(
                    400,
                    json={
                        "code": 4711,
                        "message": (
                            "Invalid access token, does not contain scopes:"
                            "[report:read:list_meeting_participants:admin]."
                        ),
                    },
                )
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, "123")
                assert result["ok"] is False
                assert result["error"] == "missing_scope"
                assert PARTICIPANTS_SCOPE in result["message"]
                # The rejected token is dropped, so a later call asks again.
                router.get(url__regex=r".*/participants").mock(
                    return_value=participants_ok([])
                )
                second = await get_meeting_participants(client, "123")
            assert second["ok"] is True
            assert token_route.call_count == 2

    run(scenario())
