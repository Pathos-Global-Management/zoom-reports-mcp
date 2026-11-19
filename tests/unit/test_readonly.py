from pathlib import Path

import httpx
import pytest
import respx

from tests.support import make_client, run
from zoom_reports_mcp.client import assert_read_only
from zoom_reports_mcp.errors import ZoomReportsError


def test_guard_allows_report_gets_and_the_token_post_only():
    assert_read_only("GET", "https://api.zoom.us/v2/report/meetings/1/participants")
    assert_read_only("POST", "https://zoom.us/oauth/token?grant_type=account_credentials")
    blocked = [
        ("DELETE", "https://api.zoom.us/v2/users/1"),
        ("PUT", "https://api.zoom.us/v2/report/meetings/1"),
        ("PATCH", "https://api.zoom.us/v2/meetings/1"),
        ("POST", "https://api.zoom.us/v2/users"),
        ("POST", "https://zoom.us/v2/users"),
        ("GET", "https://api.zoom.us/v2/users/me"),
        ("GET", "https://example.com/v2/report/meetings/1/participants"),
    ]
    for method, url in blocked:
        with pytest.raises(ZoomReportsError) as exc:
            assert_read_only(method, url)
        assert exc.value.kind == "read_only"


def test_delete_is_refused_before_any_http_call():
    async def scenario():
        async with respx.mock(assert_all_called=False) as router:
            route = router.route(url__regex=r".*").mock(return_value=httpx.Response(204))
            async with make_client() as client:
                with pytest.raises(ZoomReportsError) as exc:
                    await client._request("DELETE", "https://api.zoom.us/v2/users/1")
            assert exc.value.kind == "read_only"
            assert route.call_count == 0

    run(scenario())


def test_package_source_has_no_mutating_http_methods():
    root = Path(__file__).resolve().parents[2] / "src" / "zoom_reports_mcp"
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for call in (".put(", ".patch(", ".delete(", ".post("):
            assert call not in text, f"{path.name} contains {call}"
