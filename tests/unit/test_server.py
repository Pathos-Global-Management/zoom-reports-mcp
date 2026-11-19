import json
import os
import sys
from datetime import timedelta

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from tests.support import run
from zoom_reports_mcp.server import mcp

EXPECTED = {
    "get_meeting_participants",
    "check_attendance",
    "list_user_meetings",
    "show_rate_summary",
}


def test_tools_are_read_only_and_do_not_say_reps():
    tools = run(mcp.list_tools())
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == EXPECTED
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        description = (tool.description or "").lower()
        assert " reps" not in f" {description} "
        assert "ctx" not in tool.inputSchema.get("properties", {})
    attendance = by_name["check_attendance"].inputSchema
    assert "prospect_email" not in attendance.get("required", [])
    assert "host_email" in attendance["required"]


def test_stdio_server_starts_and_reports_missing_credentials():
    async def scenario():
        env = os.environ.copy()
        for name in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET"):
            env.pop(name, None)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "zoom_reports_mcp"],
            env=env,
            cwd=os.getcwd(),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = {tool.name for tool in listed.tools}
                assert names == EXPECTED
                result = await session.call_tool(
                    "check_attendance",
                    {
                        "meeting_id_or_uuid": "123",
                        "host_email": "alice@example.com",
                    },
                    read_timeout_seconds=timedelta(seconds=20),
                )
        assert result.isError is False
        text = result.content[0].text
        payload = json.loads(text)
        assert payload["ok"] is False
        assert payload["error"] == "config"
        assert "ZOOM_ACCOUNT_ID" in payload["message"]

    run(scenario())
