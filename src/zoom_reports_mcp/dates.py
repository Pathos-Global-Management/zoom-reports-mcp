"""Date windows for the user meeting report.

Zoom accepts at most one month per request and only the past six months.
"""

import calendar
from datetime import date, timedelta

from zoom_reports_mcp.errors import ZoomReportsError


def parse_date(value: str, *, field: str) -> date:
    text = value.strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ZoomReportsError(
            f"{field} must be a date in YYYY-MM-DD form, not {value!r}.",
            kind="invalid_date",
        ) from None


def shift_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def earliest_report_date(today: date) -> date:
    return shift_months(today, -6)


def validate_report_range(
    start: date, end: date, today: date
) -> tuple[date, date, bool]:
    """Return the range Zoom can answer, and whether ``end`` was clamped.

    A start older than six months is an error. An end in the future is pulled
    back to today so the report still runs.
    """
    if start > end:
        raise ZoomReportsError(
            "from_date is after to_date. Put the earlier date first.",
            kind="invalid_date",
        )
    earliest = earliest_report_date(today)
    if start < earliest:
        raise ZoomReportsError(
            "Zoom meeting reports only cover the past 6 months. "
            f"The earliest date is {earliest.isoformat()}.",
            kind="lookback",
        )
    clamped = False
    if end > today:
        end = today
        clamped = True
    if start > end:
        raise ZoomReportsError(
            "That range is in the future, so there is no meeting report yet.",
            kind="invalid_date",
        )
    return start, end, clamped


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Split an inclusive range on calendar-month boundaries."""
    if end < start:
        raise ZoomReportsError(
            "from_date is after to_date. Put the earlier date first.",
            kind="invalid_date",
        )
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        if cursor.month == 12:
            next_month = date(cursor.year + 1, 1, 1)
        else:
            next_month = date(cursor.year, cursor.month + 1, 1)
        chunk_end = min(end, next_month - timedelta(days=1))
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks
