import httpx
import respx

from tests.support import make_client, participant, run, token_payload
from zoom_reports_mcp.ids import encode_zoom_path_id
from zoom_reports_mcp.reports import get_meeting_participants, show_rate_summary
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


def test_encode_zoom_ids():
    assert (
        encode_zoom_path_id("/ajXp112QmuoKj4854875==")
        == "%252FajXp112QmuoKj4854875%253D%253D"
    )
    assert encode_zoom_path_id("ab//cd==") == "ab%252F%252Fcd%253D%253D"
    assert (
        encode_zoom_path_id("ajXp+112QmuoKj4854875==")
        == "ajXp%2B112QmuoKj4854875%3D%3D"
    )
    assert encode_zoom_path_id("123456789") == "123456789"
    assert encode_zoom_path_id("alice@example.com") == "alice%40example.com"


def test_uuid_starting_with_slash_is_double_encoded_on_the_wire():
    meeting = "/ajXp112QmuoKj4854875=="

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            route = router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(
                    200, json={"participants": [participant()], "next_page_token": ""}
                )
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, meeting)
            raw = route.calls.last.request.url.raw_path.decode()
            assert "%252FajXp112QmuoKj4854875%253D%253D" in raw
            assert "/v2/report/meetings/%252FajXp112QmuoKj4854875%253D%253D/participants" in raw
            assert result["ok"] is True

    run(scenario())


def test_summary_double_encodes_a_uuid_that_contains_double_slash():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200,
                    json=token_payload([PARTICIPANTS_SCOPE, MEETINGS_SCOPE]),
                )
            )
            router.get(url__regex=r"/report/users/.+/meetings").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "meetings": [
                            {
                                "uuid": "ab//cd==",
                                "id": 9,
                                "topic": "Intro",
                                "start_time": "2026-11-02T15:00:00Z",
                                "user_email": "alice@example.com",
                            }
                        ],
                        "next_page_token": "",
                    },
                )
            )
            route = router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "participants": [
                            participant(),
                            participant(
                                name="Bob",
                                user_email="bob@example.org",
                                user_id="prospect",
                            ),
                        ],
                        "next_page_token": "",
                    },
                )
            )
            async with make_client() as client:
                result = await show_rate_summary(
                    client, "alice@example.com", "2026-11-01", "2026-11-15"
                )
            raw = route.calls.last.request.url.raw_path.decode()
            assert "ab%252F%252Fcd%253D%253D" in raw
            assert result["meetings_host_attended_with_other"] == 1

    run(scenario())
