"""CSV attendance check. Same attendance path as the MCP tool."""

import csv
from dataclasses import dataclass
from pathlib import Path

from zoom_reports_mcp.client import ZoomReadOnlyClient
from zoom_reports_mcp.errors import ZoomReportsError
from zoom_reports_mcp.reports import check_attendance

INPUT_COLUMNS = ("meeting_id", "host_email", "prospect_email", "deal_id")
RESULT_COLUMNS = (
    "host_attended",
    "host_minutes",
    "prospect_attended",
    "prospect_minutes",
    "overlap",
    "error",
)


@dataclass(frozen=True)
class CsvSummary:
    rows: int
    host_attended: int
    errors: int
    output: Path


def _normalize(name: str) -> str:
    return name.strip().lower()


def _blank_result(message: str) -> dict[str, str]:
    return {
        "host_attended": "",
        "host_minutes": "",
        "prospect_attended": "",
        "prospect_minutes": "",
        "overlap": "",
        "error": message,
    }


def _bool_cell(value: object) -> str:
    if value is None:
        return ""
    return "true" if value else "false"


def _minutes_cell(value: object) -> str:
    if value is None or value == "":
        return ""
    return f"{float(value):.2f}"


def _result_cells(result: dict, *, prospect_requested: bool) -> dict[str, str]:
    if not result.get("ok"):
        return _blank_result(str(result.get("message") or "The report failed."))
    overlap = result.get("both_present_at_same_time")
    return {
        "host_attended": _bool_cell(result.get("host_attended")),
        "host_minutes": _minutes_cell(result.get("host_minutes")),
        "prospect_attended": (
            _bool_cell(result.get("prospect_attended")) if prospect_requested else ""
        ),
        "prospect_minutes": (
            _minutes_cell(result.get("prospect_minutes")) if prospect_requested else ""
        ),
        "overlap": _bool_cell(overlap) if prospect_requested else "",
        "error": "",
    }


def _load_rows(path: Path) -> tuple[list[str], list[str], list[dict[str, str]]]:
    if not path.is_file():
        raise ZoomReportsError(f"Input file not found: {path}", kind="invalid_input")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ZoomReportsError(
                "The CSV needs a header row with meeting_id and host_email.",
                kind="invalid_input",
            )
        normalized = [_normalize(name) for name in reader.fieldnames if name]
        if len(normalized) != len(set(normalized)):
            raise ZoomReportsError(
                "The CSV header has two columns with the same name.",
                kind="invalid_input",
            )
        missing = [name for name in ("meeting_id", "host_email") if name not in normalized]
        if missing:
            raise ZoomReportsError(
                "The CSV is missing "
                + " and ".join(missing)
                + ". Required columns are meeting_id and host_email. "
                "prospect_email and deal_id are optional.",
                kind="invalid_input",
            )
        extras = [
            name
            for name in normalized
            if name not in INPUT_COLUMNS and name not in RESULT_COLUMNS
        ]
        rows: list[dict[str, str]] = []
        for raw in reader:
            item: dict[str, str] = {}
            for original, name in zip(reader.fieldnames, normalized):
                if original is None:
                    continue
                value = raw.get(original)
                item[name] = "" if value is None else value.strip()
            rows.append(item)
    return normalized, extras, rows


async def write_attendance_csv(
    client: ZoomReadOnlyClient,
    input_path: Path,
    output_path: Path,
) -> CsvSummary:
    _original, extras, rows = _load_rows(input_path)
    if not output_path.parent.exists():
        raise ZoomReportsError(
            f"Output folder does not exist: {output_path.parent}",
            kind="invalid_input",
        )
    fieldnames = list(INPUT_COLUMNS) + extras + list(RESULT_COLUMNS)
    scope_message: str | None = None
    written: list[dict[str, str]] = []
    attended = 0
    errors = 0

    for row in rows:
        base = {column: row.get(column, "") for column in INPUT_COLUMNS}
        for column in extras:
            base[column] = row.get(column, "")
        meeting_id = row.get("meeting_id", "")
        host_email = row.get("host_email", "")
        prospect = row.get("prospect_email", "")
        if scope_message is not None:
            cells = _blank_result(scope_message)
        elif not meeting_id or not host_email:
            cells = _blank_result("Each row needs meeting_id and host_email.")
        else:
            result = await check_attendance(
                client,
                meeting_id,
                host_email,
                prospect or None,
            )
            if result.get("error") == "missing_scope":
                scope_message = str(result.get("message") or "A Zoom scope is missing.")
                cells = _blank_result(scope_message)
            else:
                cells = _result_cells(result, prospect_requested=bool(prospect))
        if cells["error"]:
            errors += 1
        elif cells["host_attended"] == "true":
            attended += 1
        written.append({**base, **cells})

    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(written)

    return CsvSummary(
        rows=len(written),
        host_attended=attended,
        errors=errors,
        output=output_path,
    )
