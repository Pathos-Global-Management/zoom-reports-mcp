import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_manifest_declares_zoom_credentials_and_uv_runtime():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == "0.4"
    assert manifest["server"]["type"] == "uv"
    assert manifest["license"] == "Apache-2.0"
    config = manifest["user_config"]
    assert config["zoom_client_secret"]["sensitive"] is True
    assert config["zoom_account_id"]["required"] is True
    env = manifest["server"]["mcp_config"]["env"]
    assert env["ZOOM_ACCOUNT_ID"] == "${user_config.zoom_account_id}"
    assert env["ZOOM_CLIENT_ID"] == "${user_config.zoom_client_id}"
    assert env["ZOOM_CLIENT_SECRET"] == "${user_config.zoom_client_secret}"
    assert {tool["name"] for tool in manifest["tools"]} == {
        "get_meeting_participants",
        "check_attendance",
        "list_user_meetings",
        "show_rate_summary",
    }
    assert (ROOT / "icon.png").is_file()


def _paths_checked_for_secrets_manager_names() -> list[Path]:
    paths = [ROOT / "README.md", ROOT / "manifest.json"]
    docs = ROOT / "docs"
    if docs.is_dir():
        paths.extend(sorted(docs.glob("*.md")))
    workflow = ROOT / ".github/workflows/release-mcpb.yml"
    if workflow.is_file():
        paths.append(workflow)
    return paths


def test_docs_do_not_name_a_specific_secrets_manager():
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in _paths_checked_for_secrets_manager_names()
    )
    lowered = text.lower()
    assert "1password" not in lowered
    assert "op://" not in text
    assert "op run" not in lowered
