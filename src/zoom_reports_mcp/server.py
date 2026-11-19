"""MCP server. Tools are thin wrappers around the shared report functions."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from zoom_reports_mcp.client import ZoomReadOnlyClient
from zoom_reports_mcp.errors import ZoomReportsError, error_payload
from zoom_reports_mcp.reports import check_attendance as attend_meeting
from zoom_reports_mcp.reports import get_meeting_participants as fetch_participants
from zoom_reports_mcp.reports import list_user_meetings as fetch_user_meetings
from zoom_reports_mcp.reports import show_rate_summary as fetch_rate_summary

_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)

_INSTRUCTIONS = (
    "Read-only Zoom reports for sales-meeting attendance and show rate. "
    "Use these tools to see whether a host attended a meeting and how often "
    "they were present with at least one other person. "
    "The host email is the person who ran the meeting. "
    "This server never creates, updates, or deletes anything in Zoom."
)


@dataclass
class AppState:
    client: ZoomReadOnlyClient | None
    config_error: str | None


@asynccontextmanager
async def _lifespan(_server: FastMCP) -> AsyncIterator[AppState]:
    try:
        client = ZoomReadOnlyClient.from_env()
    except ZoomReportsError as exc:
        yield AppState(client=None, config_error=str(exc))
        return
    async with client:
        yield AppState(client=client, config_error=None)


mcp = FastMCP(
    "zoom-reports",
    instructions=_INSTRUCTIONS,
    lifespan=_lifespan,
)


async def _call(ctx: Context, action) -> dict:
    state = ctx.request_context.lifespan_context
    if not isinstance(state, AppState) or state.client is None:
        message = (
            state.config_error
            if isinstance(state, AppState) and state.config_error
            else "Zoom credentials are not configured."
        )
        return {"ok": False, "error": "config", "message": message}
    try:
        return await action(state.client)
    except ZoomReportsError as exc:
        return error_payload(exc)


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
async def get_meeting_participants(
    meeting_id_or_uuid: Annotated[
        str,
        Field(
            description=(
                "Zoom meeting id or meeting UUID. Pass the raw UUID. "
                "UUIDs that start with / or contain // are double-encoded for you. "
                "A numeric meeting id returns the latest instance only."
            )
        ),
    ],
    ctx: Context,
) -> dict:
    """List who joined a past Zoom meeting.

    Calls the meeting participant report and follows next_page_token until
    the report is complete. Each row is one join segment. Duration is seconds,
    as Zoom sends it. Read-only.
    """
    return await _call(ctx, lambda client: fetch_participants(client, meeting_id_or_uuid))


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
async def check_attendance(
    meeting_id_or_uuid: Annotated[
        str,
        Field(description="Zoom meeting id or meeting UUID of the sales meeting."),
    ],
    host_email: Annotated[
        str,
        Field(description="Email of the host who ran the meeting."),
    ],
    ctx: Context,
    prospect_email: Annotated[
        str | None,
        Field(
            description=(
                "Email of the other person, if you want them checked too. "
                "Omit it to check only the host."
            )
        ),
    ] = None,
) -> dict:
    """Check whether the host attended a Zoom meeting.

    Minutes are the sum of every time that person joined, including rejoins.
    Waiting-room time does not count. When a prospect email is given, also
    reports whether the two were in the meeting at the same time. Read-only.
    """
    return await _call(
        ctx,
        lambda client: attend_meeting(
            client, meeting_id_or_uuid, host_email, prospect_email
        ),
    )


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
async def list_user_meetings(
    user_email: Annotated[
        str,
        Field(description="Email of the host whose past meetings you want."),
    ],
    from_date: Annotated[str, Field(description="Start date, YYYY-MM-DD, inclusive.")],
    to_date: Annotated[str, Field(description="End date, YYYY-MM-DD, inclusive.")],
    ctx: Context,
) -> dict:
    """List past Zoom meetings for one host.

    The range is split into calendar months, which is as much as Zoom returns
    in one report call, and it must fall inside the past 6 months. Needs the
    user meeting-report scope. If that scope is not on the app yet, the tool
    explains which scope to add instead of failing opaquely. Read-only.
    """
    return await _call(
        ctx,
        lambda client: fetch_user_meetings(client, user_email, from_date, to_date),
    )


@mcp.tool(annotations=_READ_ONLY, structured_output=False)
async def show_rate_summary(
    user_email: Annotated[
        str,
        Field(description="Email of the host."),
    ],
    from_date: Annotated[str, Field(description="Start date, YYYY-MM-DD, inclusive.")],
    to_date: Annotated[str, Field(description="End date, YYYY-MM-DD, inclusive.")],
    ctx: Context,
) -> dict:
    """Count meetings the host actually attended with someone else.

    Lists that person's past meetings, then reads each participant report one
    call at a time so the Heavy report rate limit is respected. A meeting
    counts when the host was in the meeting and at least one other
    person was too. Read-only.
    """
    return await _call(
        ctx,
        lambda client: fetch_rate_summary(client, user_email, from_date, to_date),
    )
