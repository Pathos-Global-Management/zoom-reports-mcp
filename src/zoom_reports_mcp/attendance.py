"""Decide who attended from a Zoom participant report.

Zoom returns one row per join segment. A person who drops and rejoins is
several rows. Duration on each row is seconds. Waiting-room time is not
attendance.
"""

from dataclasses import dataclass
from datetime import datetime, timezone


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _format_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _duration_seconds(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


@dataclass(frozen=True)
class Participant:
    name: str
    user_email: str
    join_time: str
    leave_time: str
    duration: int | None
    status: str
    user_id: str
    joined_at: datetime | None
    left_at: datetime | None

    def public(self) -> dict:
        return {
            "name": self.name,
            "user_email": self.user_email,
            "join_time": self.join_time,
            "leave_time": self.leave_time,
            "duration": self.duration,
            "status": self.status,
        }

    @property
    def in_meeting(self) -> bool:
        return self.status != "in_waiting_room"

    @property
    def seconds(self) -> int:
        if self.duration is not None and self.duration > 0:
            return self.duration
        if self.joined_at and self.left_at and self.left_at > self.joined_at:
            return int((self.left_at - self.joined_at).total_seconds())
        return 0

    @property
    def identity(self) -> str:
        if self.user_email:
            return "email:" + self.user_email.casefold()
        return f"row:{self.name.casefold()}|{self.user_id}|{self.join_time}|{self.leave_time}"


def parse_participant(row: dict) -> Participant:
    status = str(row.get("status") or "in_meeting").strip().lower()
    join_time = str(row.get("join_time") or "")
    leave_time = str(row.get("leave_time") or "")
    return Participant(
        name=str(row.get("name") or ""),
        user_email=str(row.get("user_email") or "").strip(),
        join_time=join_time,
        leave_time=leave_time,
        duration=_duration_seconds(row.get("duration")),
        status=status,
        user_id=str(row.get("user_id") or row.get("id") or ""),
        joined_at=_parse_time(join_time),
        left_at=_parse_time(leave_time),
    )


def _same_email(left: str, right: str) -> bool:
    return left.strip().casefold() == right.strip().casefold()


@dataclass(frozen=True)
class PersonTime:
    attended: bool
    minutes: float
    first_join: str | None
    intervals: tuple[tuple[datetime, datetime], ...]


def _person_time(participants: list[Participant], email: str) -> PersonTime:
    matched = [
        person
        for person in participants
        if person.in_meeting and person.user_email and _same_email(person.user_email, email)
    ]
    seconds = sum(person.seconds for person in matched)
    joins = [person.joined_at for person in matched if person.joined_at is not None]
    intervals: list[tuple[datetime, datetime]] = []
    for person in matched:
        if person.joined_at and person.left_at and person.left_at > person.joined_at:
            intervals.append((person.joined_at, person.left_at))
    first = _format_time(min(joins)) if joins else None
    return PersonTime(
        attended=bool(matched),
        minutes=round(seconds / 60, 2),
        first_join=first,
        intervals=tuple(intervals),
    )


def _overlaps(
    left: tuple[tuple[datetime, datetime], ...],
    right: tuple[tuple[datetime, datetime], ...],
) -> bool:
    for start_a, end_a in left:
        for start_b, end_b in right:
            if max(start_a, start_b) < min(end_a, end_b):
                return True
    return False


def assess_attendance(
    rows: list[dict], host_email: str, prospect_email: str | None
) -> dict:
    participants = [parse_participant(row) for row in rows]
    host = _person_time(participants, host_email)
    prospect_text = prospect_email.strip() if prospect_email else ""
    result: dict = {
        "host_email": host_email.strip(),
        "prospect_email": prospect_text or None,
        "host_attended": host.attended,
        "host_minutes": host.minutes,
        "host_first_join_time": host.first_join,
        "participant_count": len(participants),
    }
    if not prospect_text:
        result["prospect_attended"] = None
        result["prospect_minutes"] = None
        result["prospect_first_join_time"] = None
        result["both_present_at_same_time"] = None
        return result

    prospect = _person_time(participants, prospect_text)
    result["prospect_attended"] = prospect.attended
    result["prospect_minutes"] = prospect.minutes
    result["prospect_first_join_time"] = prospect.first_join
    if not host.attended or not prospect.attended:
        result["both_present_at_same_time"] = False
    elif not host.intervals or not prospect.intervals:
        result["both_present_at_same_time"] = None
    else:
        result["both_present_at_same_time"] = _overlaps(host.intervals, prospect.intervals)
    return result


def other_participant_count(rows: list[dict], host_email: str) -> int:
    """How many other people were in the meeting, not only the waiting room."""
    identities: set[str] = set()
    for person in (parse_participant(row) for row in rows):
        if not person.in_meeting:
            continue
        if person.user_email and _same_email(person.user_email, host_email):
            continue
        identities.add(person.identity)
    return len(identities)
