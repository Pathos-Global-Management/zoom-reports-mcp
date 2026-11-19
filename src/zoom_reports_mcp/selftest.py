"""One live read: a token, then one participant report, printed redacted."""

from zoom_reports_mcp.client import ZoomReadOnlyClient
from zoom_reports_mcp.errors import ZoomReportsError
from zoom_reports_mcp.redact import redact_email, redact_name, redact_text
from zoom_reports_mcp.reports import get_meeting_participants


async def run_selftest(meeting_id: str) -> int:
    meeting_id = meeting_id.strip()
    if not meeting_id:
        print("Pass a Zoom meeting id or UUID, for example: zoom-reports-mcp --selftest 123456789")
        return 1
    try:
        client = ZoomReadOnlyClient.from_env()
    except ZoomReportsError as exc:
        print(str(exc))
        return 1
    try:
        async with client:
            status = await client.token_status()
            report = await get_meeting_participants(client, meeting_id)
    except ZoomReportsError as exc:
        print(str(exc))
        return 1
    if not report.get("ok"):
        print(str(report.get("message") or "The participant report failed."))
        return 1

    participants = report["participants"]
    lines = [
        "zoom-reports-mcp self-test (read-only)",
        (
            "Token: acquired, refresh in about "
            f"{status['seconds_until_refresh']}s (token not shown)"
        ),
        "Scopes: " + (", ".join(status["scopes"]) if status["scopes"] else "(none listed)"),
        f"Meeting: {report['meeting_id']}",
        f"Participant rows: {report['participant_count']}",
    ]
    if participants:
        sample = participants[0]
        lines.append(
            "Sample: "
            f"{redact_name(str(sample.get('name') or ''))} "
            f"{redact_email(str(sample.get('user_email') or ''))} "
            f"joined {sample.get('join_time') or '(no time)'} "
            f"status {sample.get('status') or '(none)'}"
        )
    lines.append(
        "Calls: POST https://zoom.us/oauth/token and "
        "GET /v2/report/meetings/{id}/participants"
    )
    print(redact_text("\n".join(lines)))
    return 0
