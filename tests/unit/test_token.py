import base64
import json
import logging

import httpx
import respx

from tests.support import (
    ACCESS_TOKEN,
    CLIENT_ID,
    CLIENT_SECRET,
    Clock,
    make_client,
    participants_ok,
    run,
    token_payload,
)
from zoom_reports_mcp.reports import get_meeting_participants
from zoom_reports_mcp.scopes import PARTICIPANTS_SCOPE


def test_token_is_cached_until_shortly_before_expiry():
    clock = Clock()

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            token_route = router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200,
                    json=token_payload([PARTICIPANTS_SCOPE], expires_in=3600),
                )
            )
            router.get(url__regex=r".*/participants").mock(
                return_value=participants_ok([])
            )
            async with make_client(clock=clock) as client:
                await get_meeting_participants(client, "1")
                await get_meeting_participants(client, "2")
                assert token_route.call_count == 1
                clock.advance(3539)
                await get_meeting_participants(client, "3")
                assert token_route.call_count == 1
                clock.advance(1)
                await get_meeting_participants(client, "4")
                assert token_route.call_count == 2
            request = token_route.calls.last.request
            assert request.url.params["grant_type"] == "account_credentials"
            assert "account_id" in request.url.params
            assert CLIENT_SECRET not in str(request.url)
            encoded = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
            assert request.headers["authorization"] == f"Basic {encoded}"

    run(scenario())


def test_secrets_are_not_logged_or_returned(caplog):
    caplog.set_level(logging.DEBUG)

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(
                    200, json=token_payload([PARTICIPANTS_SCOPE])
                )
            )
            router.get(url__regex=r".*/participants").mock(
                return_value=participants_ok([])
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, "42")
                status = await client.token_status()
                assert "access_token" not in status
                assert ACCESS_TOKEN not in repr(client)
                assert ACCESS_TOKEN not in json.dumps(result)
                assert CLIENT_SECRET not in json.dumps(result)

    run(scenario())
    assert ACCESS_TOKEN not in caplog.text
    assert CLIENT_SECRET not in caplog.text
    assert "Requesting a Zoom access token" in caplog.text


def test_rejected_credentials_do_not_echo_the_secret():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            router.post("https://zoom.us/oauth/token").mock(
                return_value=httpx.Response(401, json={"error": "invalid_client"})
            )
            participants = router.get(url__regex=r".*/participants").mock(
                return_value=participants_ok([])
            )
            async with make_client() as client:
                result = await get_meeting_participants(client, "42")
            assert result["ok"] is False
            assert result["error"] == "auth"
            assert CLIENT_SECRET not in result["message"]
            assert "ZOOM_CLIENT_SECRET" in result["message"]
            assert participants.call_count == 0

    run(scenario())
