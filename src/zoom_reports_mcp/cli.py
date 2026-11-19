"""Command line entry: MCP server, attendance CSV, or a redacted self-test."""

import argparse
import asyncio
import sys
from pathlib import Path

from zoom_reports_mcp import __version__
from zoom_reports_mcp.errors import ZoomReportsError
from zoom_reports_mcp.redact import install_redacting_log_filter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zoom-reports-mcp",
        description=(
            "Read-only Zoom reports. Checks whether a host attended a sales "
            "meeting, and can summarize show rate. With no command, starts the MCP server on stdio."
        ),
    )
    parser.add_argument("--version", action="version", version=f"zoom-reports-mcp {__version__}")
    parser.add_argument(
        "--selftest",
        metavar="MEETING_ID",
        help=(
            "Fetch a token and one participant report, then print a redacted "
            "summary. The token and the app secret are not printed."
        ),
    )
    commands = parser.add_subparsers(dest="command")
    attendance = commands.add_parser(
        "attendance",
        help="Read a CSV of meetings and write who attended.",
    )
    attendance.add_argument(
        "--input",
        required=True,
        help="CSV with meeting_id, host_email, and optional prospect_email and deal_id.",
    )
    attendance.add_argument(
        "--output",
        required=True,
        help=(
            "CSV to write. Keeps the input columns and adds host_attended, "
            "host_minutes, prospect_attended, prospect_minutes, overlap, and error."
        ),
    )
    return parser


async def _run_attendance(input_path: str, output_path: str) -> int:
    from zoom_reports_mcp.client import ZoomReadOnlyClient
    from zoom_reports_mcp.csv_attendance import write_attendance_csv

    try:
        client = ZoomReadOnlyClient.from_env()
    except ZoomReportsError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        async with client:
            summary = await write_attendance_csv(
                client, Path(input_path), Path(output_path)
            )
    except ZoomReportsError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Wrote {summary.rows} rows to {summary.output}")
    print(f"Hosts attended: {summary.host_attended}")
    print(f"Rows with errors: {summary.errors}")
    if summary.errors:
        print("Open the error column before treating a blank attendance cell as a no-show.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.selftest and args.command:
        parser.error("--selftest cannot be combined with another command")
    if args.selftest:
        from zoom_reports_mcp.selftest import run_selftest

        return asyncio.run(run_selftest(args.selftest))
    if args.command == "attendance":
        return asyncio.run(_run_attendance(args.input, args.output))
    install_redacting_log_filter()
    from zoom_reports_mcp.server import mcp

    mcp.run(transport="stdio")
    return 0
