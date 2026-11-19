#!/usr/bin/env bash
# Build the Claude Desktop extension. Requires the mcpb CLI:
#   npm install -g @anthropic-ai/mcpb
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if command -v mcpb >/dev/null 2>&1; then
  mcpb_cmd=(mcpb)
else
  mcpb_cmd=(npx --yes @anthropic-ai/mcpb)
fi

"${mcpb_cmd[@]}" validate manifest.json
mkdir -p dist
"${mcpb_cmd[@]}" pack . dist/zoom-reports.mcpb
echo "Wrote dist/zoom-reports.mcpb"
