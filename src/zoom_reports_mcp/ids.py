"""Encode Zoom path ids the way the report API requires."""

from urllib.parse import quote, urlencode

import httpx


def encode_zoom_path_id(value: str) -> str:
    """Encode one path segment.

    Zoom double-decodes meeting UUIDs that start with ``/`` or contain ``//``.
    Those must be percent-encoded twice. Every other id is encoded once so
    ``+``, ``=``, and ``@`` remain inside a single path segment.
    """
    text = value.strip()
    if text.startswith("/") or "//" in text:
        return quote(quote(text, safe=""), safe="")
    return quote(text, safe="")


def report_url(path: str, params: list[tuple[str, str]]) -> httpx.URL:
    """Build an API URL without letting the client re-encode the path.

    ``path`` is already encoded and begins with ``/v2/report/``.
    """
    query = urlencode(params, doseq=True)
    raw = path.encode("ascii")
    if query:
        raw += b"?" + query.encode("ascii")
    return httpx.URL("https://api.zoom.us").copy_with(raw_path=raw)
