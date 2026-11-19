# Releasing

This is for maintainers who publish a new version.

## Tests

Python 3.11 or newer. From a checkout:

```bash
uv sync
uv run pytest
```

`make test` runs the same pytest command. The suite includes unit tests and the Gherkin acceptance specs in `tests/acceptance/features/`. HTTP is mocked. Nothing in the test suite calls Zoom. Do not point the tests at a real account.

## Build the desktop extension

Install the [`mcpb`](https://github.com/modelcontextprotocol/mcpb) CLI if you want it on your `PATH`:

```bash
npm install -g @anthropic-ai/mcpb
```

Then either:

```bash
make mcpb
```

or:

```bash
./scripts/build_mcpb.sh
```

The script validates `manifest.json` (`mcpb validate`) and packs `dist/zoom-reports.mcpb` (`mcpb pack`). If `mcpb` is not on your `PATH`, it falls back to `npx --yes @anthropic-ai/mcpb`. The bundle uses the UV runtime: Claude Desktop installs Python and the project's dependencies on the user's machine. A copy of those wheels is not inside the file, so one download works on macOS, Windows and Linux.

`dist/` is gitignored. Attach the file to the GitHub release; do not commit it.

## Version numbers

Bump the version in both of these files, and keep them the same:

- `pyproject.toml` (`version`)
- `manifest.json` (`version`)

Also update `__version__` in `src/zoom_reports_mcp/__init__.py`, which is what `--version` prints. The user-agent string in `src/zoom_reports_mcp/client.py` should match.

Use a `vX.Y.Z` tag, for example `v0.2.0`.

## Tag and publish the release

Commit the version bump, then tag and push:

```bash
git tag v0.2.0
git push origin main
git push origin v0.2.0
```

Build the extension if you have not already, then create the GitHub release and attach the `.mcpb`:

```bash
gh release create v0.2.0 dist/zoom-reports.mcpb \
  --title "v0.2.0" \
  --notes "Claude Desktop extension. Download zoom-reports.mcpb, double-click it, and enter your Zoom Account ID, Client ID, and Client Secret."
```

## Build-on-tag workflow

A GitHub Actions workflow can validate, pack and attach `zoom-reports.mcpb` when a `v*` tag is pushed. This repository does not include that workflow yet. Adding or changing files under `.github/workflows` needs a GitHub token with the `workflow` permission. Someone with that permission can add it later.
