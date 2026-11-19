import asyncio

import httpx
import respx

from tests.support import make_client, participant, run, token_payload
from zoom_reports_mcp.reports import get_meeting_participants, show_rate_summary
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


def _token(router, scopes):
    return router.post("https://zoom.us/oauth/token").mock(
        return_value=httpx.Response(200, json=token_payload(scopes))
    )


def test_retry_after_header_is_honored():
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            _token(router, [PARTICIPANTS_SCOPE])
            calls = {"n": 0}

            def side(_request: httpx.Request) -> httpx.Response:
                calls["n"] += 1
                if calls["n"] == 1:
                    return httpx.Response(
                        429,
                        headers={"Retry-After": "3"},
                        json={"message": "too many"},
                    )
                return httpx.Response(
                    200, json={"participants": [participant()], "next_page_token": ""}
                )

            router.get(url__regex=r".*/participants").mock(side_effect=side)
            async with make_client(sleep=sleep) as client:
                result = await get_meeting_participants(client, "123")
            assert result["ok"] is True
            assert result["participant_count"] == 1
            assert sleeps == [3.0]

    run(scenario())


def test_backoff_when_zoom_omits_retry_after_and_gives_up():
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            _token(router, [PARTICIPANTS_SCOPE])
            router.get(url__regex=r".*/participants").mock(
                return_value=httpx.Response(429, json={"message": "too many"})
            )
            async with make_client(sleep=sleep) as client:
                result = await get_meeting_participants(client, "123")
            assert result["ok"] is False
            assert result["error"] == "rate_limit"
            assert "Heavy" in result["message"]
            assert sleeps == [1.0, 2.0, 4.0, 8.0]

    run(scenario())


def test_a_retry_finishes_before_the_next_meeting_is_requested():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            _token(router, [PARTICIPANTS_SCOPE, MEETINGS_SCOPE])
            router.get(url__regex=r".*/users/.*/meetings").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "meetings": [
                            {"uuid": "aaa", "id": 1, "topic": "A", "start_time": "2026-11-02T15:00:00Z"},
                            {"uuid": "bbb", "id": 2, "topic": "B", "start_time": "2026-11-03T15:00:00Z"},
                        ],
                        "next_page_token": "",
                    },
                )
            )
            seen: list[str] = []
            aaa_calls = {"n": 0}

            def side(request: httpx.Request) -> httpx.Response:
                seen.append(request.url.path)
                if request.url.path.endswith("/aaa/participants"):
                    aaa_calls["n"] += 1
                    if aaa_calls["n"] == 1:
                        return httpx.Response(429, headers={"Retry-After": "0"})
                rows = [participant(), participant(name="Bob", user_email="bob@example.org")]
                return httpx.Response(200, json={"participants": rows, "next_page_token": ""})

            router.get(url__regex=r".*/participants").mock(side_effect=side)

            async def sleep(_seconds: float) -> None:
                return None

            async with make_client(sleep=sleep) as client:
                result = await show_rate_summary(
                    client, "alice@example.com", "2026-11-01", "2026-11-15"
                )
            assert seen == [
                "/v2/report/meetings/aaa/participants",
                "/v2/report/meetings/aaa/participants",
                "/v2/report/meetings/bbb/participants",
            ]
            assert result["ok"] is True
            assert result["meetings_host_attended_with_other"] == 2

    run(scenario())


def test_overlapping_participant_calls_stay_sequential():
    async def scenario():
        in_flight = 0
        peak = 0

        async def side(_request: httpx.Request) -> httpx.Response:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.05)
            in_flight -= 1
            return httpx.Response(200, json={"participants": [], "next_page_token": ""})

        async with respx.mock(assert_all_called=False) as router:
            _token(router, [PARTICIPANTS_SCOPE])
            router.get(url__regex=r".*/participants").mock(side_effect=side)
            async with make_client() as client:
                await asyncio.gather(
                    client.get_participant_rows("111"),
                    client.get_participant_rows("222"),
                )
        assert peak == 1

    run(scenario())
