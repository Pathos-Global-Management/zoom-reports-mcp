# Install

You can use this project from Claude Desktop, from Claude Code, or as a command that writes a CSV. All three need the Zoom Account ID, Client ID and Client Secret from the Server-to-Server app. An admin sets that app up in [Zoom admin setup](zoom-admin-setup.md).

## Claude Desktop (one-click)

This is the usual route. You do not need developer mode, a terminal, or a separate Python install.

1. Download `zoom-reports.mcpb` from [Releases](https://github.com/Pathos-Global-Management/zoom-reports-mcp/releases).
2. Double-click the file.
3. When Claude Desktop shows the install screen, enter the Account ID, Client ID and Client Secret.

The first launch downloads the Python runtime and the project's dependencies. That needs a network connection and can take about a minute.

The extension file is not signed, so Claude Desktop may show a warning. That is expected. Only install a file you downloaded from this project's Releases page.

Claude Desktop stores the client secret in the operating system keychain.

## Claude Code

Install [uv](https://docs.astral.sh/uv/) so `uvx` is on your `PATH`. Replace the three dots with your values. Do not commit them.

```bash
claude mcp add zoom-reports \
  --env ZOOM_ACCOUNT_ID=... \
  --env ZOOM_CLIENT_ID=... \
  --env ZOOM_CLIENT_SECRET=... \
  -- uvx --from git+https://github.com/Pathos-Global-Management/zoom-reports-mcp.git zoom-reports-mcp
```

## Manual Claude Desktop config

If you would rather edit the config file yourself, put this in `claude_desktop_config.json` and replace the placeholders. Restart Claude Desktop after saving. The server speaks MCP on stdio and does not open a port. With no extra arguments, `zoom-reports-mcp` waits for the client.

```json
{
  "mcpServers": {
    "zoom-reports": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/Pathos-Global-Management/zoom-reports-mcp.git",
        "zoom-reports-mcp"
      ],
      "env": {
        "ZOOM_ACCOUNT_ID": "YOUR_ACCOUNT_ID",
        "ZOOM_CLIENT_ID": "YOUR_CLIENT_ID",
        "ZOOM_CLIENT_SECRET": "YOUR_CLIENT_SECRET"
      }
    }
  }
}
```

## Check that it works

With the three environment variables set, this fetches one token and one participant report, then prints a redacted summary. Names and emails are masked. The token is not printed.

```bash
uvx --from git+https://github.com/Pathos-Global-Management/zoom-reports-mcp.git zoom-reports-mcp --selftest 81234567890
```

From a checkout:

```bash
uv run zoom-reports-mcp --selftest 81234567890
```

A good run looks like this:

```text
zoom-reports-mcp self-test (read-only)
Token: acquired, refresh in about 3540s (token not shown)
Scopes: report:read:list_meeting_participants:admin
Meeting: 81234567890
Participant rows: 2
Sample: A*** a***@example.com joined 2026-11-01T15:00:00Z status in_meeting
Calls: POST https://zoom.us/oauth/token and GET /v2/report/meetings/{id}/participants
```

If the meetings scope is not on the app yet, participant checks still work. Listing meetings tells you to add `report:read:user:admin`. After you add a scope, run the command again. The next call asks Zoom for a new token.

## Attendance CSV

If you only want a spreadsheet, you do not need Claude.

```bash
zoom-reports-mcp attendance --input meetings.csv --output attendance.csv
```

From a checkout, use `uv run zoom-reports-mcp attendance ...`. The three Zoom environment variables must be set. Keep them in a secrets manager and inject them when you run the command. Do not paste the client secret into a shell profile as plain text.

The input CSV needs `meeting_id` and `host_email`. `prospect_email` and `deal_id` are optional. Any other columns are copied through. The output adds `host_attended`, `host_minutes`, `prospect_attended`, `prospect_minutes`, `overlap` and `error`.

When the `error` column is set, ignore the attendance columns for that row. An error is not a no-show. A missing scope is written on every remaining row and Zoom is not called again for that file. One bad meeting does not stop the rest.

See the [README](../README.md#csv) for the column list and a sample row.

## Update or uninstall

**Claude Desktop.** Download the newer `zoom-reports.mcpb` from Releases and double-click it. To uninstall, remove the Zoom meeting attendance extension in Claude Desktop settings.

**Claude Code.** Run the `claude mcp add` command again to refresh the install. To force `uvx` to download a fresh copy, add `--refresh` before `--from`. To uninstall, run `claude mcp remove zoom-reports`.

**Manual config.** Change or delete the `zoom-reports` block in `claude_desktop_config.json`, then restart Claude Desktop. To pick up a newer version from git, run the same `uvx` command with `--refresh`.

If a Client Secret was rotated, update the value in Claude Desktop, in the `claude mcp add` environment, or in the JSON config, and try again.
