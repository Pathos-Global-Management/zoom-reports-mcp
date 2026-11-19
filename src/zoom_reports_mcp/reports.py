"""Report operations shared by the MCP tools and the CSV command."""

from zoom_reports_mcp.attendance import assess_attendance, other_participant_count, parse_participant
from zoom_reports_mcp.client import ZoomReadOnlyClient
from zoom_reports_mcp.dates import month_chunks, parse_date, validate_report_range
from zoom_reports_mcp.errors import ZoomReportsError, error_payload
from zoom_reports_mcp.scopes import MEETINGS_SCOPE, PARTICIPANTS_SCOPE


def _meeting_key(row: dict) -> str:
    uuid = str(row.get("uuid") or "").strip()
    if uuid:
        return uuid
    return str(row.get("id") or "").strip()


def _public_meeting(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "uuid": str(row.get("uuid") or ""),
        "topic": str(row.get("topic") or ""),
        "start_time": str(row.get("start_time") or ""),
        "end_time": str(row.get("end_time") or ""),
        "duration_minutes": row.get("duration"),
        "participants_count": row.get("participants_count"),
        "host_email": str(row.get("user_email") or ""),
    }


async def get_meeting_participants(client: ZoomReadOnlyClient, meeting_id: str) -> dict:
    try:
        rows = await client.get_participant_rows(meeting_id)
    except ZoomReportsError as exc:
        return error_payload(exc)
    participants = [parse_participant(row).public() for row in rows]
    return {
        "ok": True,
        "meeting_id": meeting_id.strip(),
        "participant_count": len(participants),
        "participants": participants,
    }


async def check_attendance(
    client: ZoomReadOnlyClient,
    meeting_id: str,
    host_email: str,
    prospect_email: str | None = None,
) -> dict:
    host = host_email.strip()
    if not host:
        return error_payload(
            ZoomReportsError("A host email is required.", kind="invalid_input")
        )
    try:
        rows = await client.get_participant_rows(meeting_id)
    except ZoomReportsError as exc:
        return error_payload(exc)
    assessed = assess_attendance(rows, host, prospect_email)
    return {"ok": True, "meeting_id": meeting_id.strip(), **assessed}


async def list_user_meetings(
    client: ZoomReadOnlyClient,
    user_email: str,
    from_date: str,
    to_date: str,
) -> dict:
    try:
        email = user_email.strip()
        if not email:
            raise ZoomReportsError(
                "A host email is required.", kind="invalid_input"
            )
        start = parse_date(from_date, field="from_date")
        end = parse_date(to_date, field="to_date")
        start, end, clamped = validate_report_range(start, end, client.today())
        chunks = month_chunks(start, end)
        meetings: list[dict] = []
        seen: set[str] = set()
        for chunk_start, chunk_end in chunks:
            for row in await client.get_meetings_chunk(email, chunk_start, chunk_end):
                key = _meeting_key(row)
                if not key or key in seen:
                    continue
                seen.add(key)
                meetings.append(row)
    except ZoomReportsError as exc:
        return error_payload(exc)
    return {
        "ok": True,
        "user_email": email,
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "to_date_clamped": clamped,
        "chunks": [
            {"from": chunk_start.isoformat(), "to": chunk_end.isoformat()}
            for chunk_start, chunk_end in chunks
        ],
        "meeting_count": len(meetings),
        "meetings": [_public_meeting(row) for row in meetings],
        "note": (
            "Zoom only includes a meeting in this report when it had at least "
            "two unique participants. A meeting id (not a UUID) refers to the "
            "latest instance of that id."
        ),
    }


async def show_rate_summary(
    client: ZoomReadOnlyClient,
    user_email: str,
    from_date: str,
    to_date: str,
) -> dict:
    try:
        start = parse_date(from_date, field="from_date")
        end = parse_date(to_date, field="to_date")
        validate_report_range(start, end, client.today())
        await client.ensure_scopes([PARTICIPANTS_SCOPE, MEETINGS_SCOPE])
    except ZoomReportsError as exc:
        return error_payload(exc)

    listed = await list_user_meetings(client, user_email, from_date, to_date)
    if not listed.get("ok"):
        return listed

    per_meeting: list[dict] = []
    for meeting in listed["meetings"]:
        lookup = meeting["uuid"] or str(meeting["id"] or "")
        try:
            rows = await client.get_participant_rows(lookup)
        except ZoomReportsError as exc:
            if exc.kind in {"missing_scope", "rate_limit", "auth", "config"}:
                payload = error_payload(exc)
                payload["meetings"] = per_meeting
                return payload
            per_meeting.append(
                {
                    "id": meeting["id"],
                    "uuid": meeting["uuid"],
                    "topic": meeting["topic"],
                    "start_time": meeting["start_time"],
                    "host_attended": False,
                    "host_minutes": 0,
                    "other_participant_count": 0,
                    "host_attended_with_other": False,
                    "error": str(exc),
                }
            )
            continue
        assessed = assess_attendance(rows, listed["user_email"], None)
        others = other_participant_count(rows, listed["user_email"])
        attended_with_other = bool(assessed["host_attended"] and others >= 1)
        per_meeting.append(
            {
                "id": meeting["id"],
                "uuid": meeting["uuid"],
                "topic": meeting["topic"],
                "start_time": meeting["start_time"],
                "host_attended": assessed["host_attended"],
                "host_minutes": assessed["host_minutes"],
                "host_first_join_time": assessed["host_first_join_time"],
                "other_participant_count": others,
                "host_attended_with_other": attended_with_other,
                "error": "",
            }
        )

    attended = sum(1 for meeting in per_meeting if meeting["host_attended_with_other"])
    return {
        "ok": True,
        "user_email": listed["user_email"],
        "from_date": listed["from_date"],
        "to_date": listed["to_date"],
        "to_date_clamped": listed["to_date_clamped"],
        "meetings_found": listed["meeting_count"],
        "meetings_host_attended_with_other": attended,
        "meetings": per_meeting,
        "note": (
            "Counted meetings are ones where the host was in the "
            "meeting (not only the waiting room) with at least one other "
            "person. Calls are sequential because the report API is Heavy."
        ),
    }
