"""Shared fixtures for mocked Zoom HTTP."""

import asyncio
from datetime import date

import httpx
import respx

from zoom_reports_mcp.client import ZoomReadOnlyClient
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE

ACCOUNT_ID = "account-id-value-should-not-leak"
CLIENT_ID = "client-id-value-should-not-leak"
CLIENT_SECRET = "client-secret-value-should-not-leak"
ACCESS_TOKEN = "access-token-value-should-not-leak"
TODAY = date(2026, 11, 19)
BOTH_SCOPES = [PARTICIPANTS_SCOPE, MEETINGS_SCOPE]


class Clock:
    def __init__(self, now: float = 1_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def token_payload(
    scopes: list[str] | None = None,
    *,
    expires_in: int = 3600,
    token: str = ACCESS_TOKEN,
    include_scope: bool = True,
) -> dict:
    body = {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "api_url": "https://api.zoom.us",
    }
    if include_scope:
        body["scope"] = " ".join(BOTH_SCOPES if scopes is None else scopes)
    return body


def participant(**overrides) -> dict:
    row = {
        "name": "Alice",
        "user_email": "alice@example.com",
        "join_time": "2026-11-01T15:00:00Z",
        "leave_time": "2026-11-01T15:10:00Z",
        "duration": 600,
        "status": "in_meeting",
        "user_id": "host-user",
    }
    row.update(overrides)
    return row


def make_client(**kwargs) -> ZoomReadOnlyClient:
    clock = kwargs.pop("clock", None)
    sleep = kwargs.pop("sleep", None)
    today = kwargs.pop("today", None)
    return ZoomReadOnlyClient(
        kwargs.pop("account_id", ACCOUNT_ID),
        kwargs.pop("client_id", CLIENT_ID),
        kwargs.pop("client_secret", CLIENT_SECRET),
        clock=clock,
        sleep=sleep,
        today=today or (lambda: TODAY),
    )


def participants_ok(rows: list[dict] | None = None, *, next_page_token: str = "") -> httpx.Response:
    return httpx.Response(
        200,
        json={"participants": [] if rows is None else rows, "next_page_token": next_page_token},
    )


async def with_zoom(action, *, scopes=None, setup, clock=None, sleep=None, today=None):
    async with respx.mock(assert_all_called=False) as router:
        token_route = router.post("https://zoom.us/oauth/token").mock(
            return_value=httpx.Response(200, json=token_payload(scopes))
        )
        setup(router)
        async with make_client(clock=clock, sleep=sleep, today=today) as client:
            result = await action(client)
        return result, router, token_route


def run(coro):
    return asyncio.run(coro)
