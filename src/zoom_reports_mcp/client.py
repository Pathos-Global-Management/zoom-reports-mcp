"""Read-only Zoom report client.

The only POST this process sends is the Server-to-Server token request to
https://zoom.us/oauth/token. Every Zoom API call is a GET under /v2/report/.
Anything else is refused before it touches the network.
"""

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date

import httpx

from zoom_reports_mcp.errors import ZoomReportsError, missing_scope_error
from zoom_reports_mcp.ids import encode_zoom_path_id, report_url
from zoom_reports_mcp.redact import (
    install_redacting_log_filter,
    redact_text,
    register_secret,
)
from zoom_reports_mcp.scopes import (
    MEETINGS_SCOPE,
    PARTICIPANTS_SCOPE,
    missing_scopes,
    parse_scope_header,
)

TOKEN_URL = "https://zoom.us/oauth/token"
USER_AGENT = "zoom-reports-mcp/0.1.0 (read-only)"
PAGE_SIZE = "300"
MAX_PAGES = 100
TOKEN_SKEW_SECONDS = 60
MAX_ATTEMPTS = 5
BACKOFF_START_SECONDS = 1.0
BACKOFF_CAP_SECONDS = 32.0
REQUIRED_ENV = ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET")

_LOG = logging.getLogger("zoom_reports_mcp.client")


def assert_read_only(method: str, url: httpx.URL | str) -> None:
    """Refuse every Zoom call that is not a report GET or the token POST."""
    parsed = url if isinstance(url, httpx.URL) else httpx.URL(url)
    host = parsed.host
    path = parsed.path
    if method == "GET" and host == "api.zoom.us" and path.startswith("/v2/report/"):
        return
    if method == "POST" and host == "zoom.us" and path == "/oauth/token":
        return
    raise ZoomReportsError(
        "Blocked a non-read-only Zoom request. This program only reads reports.",
        kind="read_only",
    )


@dataclass
class _CachedToken:
    access_token: str
    expires_at: float
    scopes: frozenset[str]
    scopes_known: bool

    def __repr__(self) -> str:
        names = ",".join(sorted(self.scopes))
        return f"_CachedToken(scopes={names!r}, expires_at={self.expires_at!r})"


class ZoomReadOnlyClient:
    def __init__(
        self,
        account_id: str,
        client_id: str,
        client_secret: str,
        *,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        today: Callable[[], date] | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        install_redacting_log_filter()
        self._account_id = account_id.strip()
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        if not self._account_id or not self._client_id or not self._client_secret:
            raise ZoomReportsError(
                "ZOOM_ACCOUNT_ID, ZOOM_CLIENT_ID, and ZOOM_CLIENT_SECRET must all be set.",
                kind="config",
            )
        register_secret(self._account_id)
        register_secret(self._client_id)
        register_secret(self._client_secret)
        self._clock = clock or time.monotonic
        self._sleep = sleep or asyncio.sleep
        self._today = today or date.today
        self._http = http or httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            follow_redirects=False,
        )
        self._owns_http = http is None
        self._lock = asyncio.Lock()
        self._token: _CachedToken | None = None

    @classmethod
    def from_env(cls) -> "ZoomReadOnlyClient":
        missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
        if missing:
            raise ZoomReportsError(
                "Set "
                + ", ".join(missing)
                + " in the environment. These are the Zoom Server-to-Server "
                "OAuth credentials. They are not written to logs.",
                kind="config",
            )
        return cls(
            os.environ["ZOOM_ACCOUNT_ID"],
            os.environ["ZOOM_CLIENT_ID"],
            os.environ["ZOOM_CLIENT_SECRET"],
        )

    def __repr__(self) -> str:
        return "ZoomReadOnlyClient(read_only=True)"

    async def __aenter__(self) -> "ZoomReadOnlyClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    def today(self) -> date:
        return self._today()

    async def ensure_scopes(self, required: list[str]) -> None:
        async with self._lock:
            token = await self._ensure_token()
            self._reject_missing(token, required)

    async def token_status(self) -> dict:
        """Describe the cached token without returning the token itself."""
        async with self._lock:
            token = await self._ensure_token()
            remaining = int(token.expires_at - TOKEN_SKEW_SECONDS - self._clock())
            return {
                "scopes": sorted(token.scopes),
                "seconds_until_refresh": max(0, remaining),
            }

    async def get_participant_rows(self, meeting_id: str) -> list[dict]:
        text = meeting_id.strip()
        if not text:
            raise ZoomReportsError("A meeting id or UUID is required.", kind="invalid_input")
        path = f"/v2/report/meetings/{encode_zoom_path_id(text)}/participants"
        async with self._lock:
            return await self._paginate(path, [], "participants", [PARTICIPANTS_SCOPE])

    async def get_meetings_chunk(
        self, user_email: str, start: date, end: date
    ) -> list[dict]:
        text = user_email.strip()
        if not text:
            raise ZoomReportsError(
                "A host email is required.", kind="invalid_input"
            )
        path = f"/v2/report/users/{encode_zoom_path_id(text)}/meetings"
        params = [
            ("from", start.isoformat()),
            ("to", end.isoformat()),
            ("type", "past"),
        ]
        async with self._lock:
            return await self._paginate(path, params, "meetings", [MEETINGS_SCOPE])

    async def _paginate(
        self,
        path: str,
        params: list[tuple[str, str]],
        list_key: str,
        required: list[str],
    ) -> list[dict]:
        items: list[dict] = []
        page_token = ""
        seen: set[str] = set()
        for _ in range(MAX_PAGES):
            query = [("page_size", PAGE_SIZE), *params]
            if page_token:
                query.append(("next_page_token", page_token))
            body = await self._get_json(path, query, required)
            page = body.get(list_key) or []
            if not isinstance(page, list):
                raise ZoomReportsError(
                    "Zoom returned an unexpected report payload. Nothing was changed in Zoom.",
                    kind="http",
                )
            items.extend(row for row in page if isinstance(row, dict))
            page_token = str(body.get("next_page_token") or "").strip()
            if not page_token:
                return items
            if page_token in seen:
                raise ZoomReportsError(
                    "Zoom repeated a next_page_token, so pagination stopped. "
                    "Nothing was changed in Zoom.",
                    kind="http",
                )
            seen.add(page_token)
        raise ZoomReportsError(
            "Stopped after 100 report pages. Nothing was changed in Zoom.",
            kind="http",
        )

    async def _get_json(
        self,
        path: str,
        params: list[tuple[str, str]],
        required: list[str],
    ) -> dict:
        url = report_url(path, params)
        delay = BACKOFF_START_SECONDS
        for attempt in range(1, MAX_ATTEMPTS + 1):
            token = await self._ensure_token()
            self._reject_missing(token, required)
            response = await self._request(
                "GET",
                url,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {token.access_token}",
                    "User-Agent": USER_AGENT,
                },
            )
            body = _json_object(response)
            if response.status_code == 429:
                if attempt == MAX_ATTEMPTS:
                    break
                wait = _retry_after(response)
                if wait is None:
                    wait = delay
                    delay = min(delay * 2, BACKOFF_CAP_SECONDS)
                _LOG.info("Zoom report API returned 429; backing off")
                await self._sleep(wait)
                continue
            if _is_scope_error(response.status_code, body):
                self._token = None
                raise missing_scope_error(required)
            if response.status_code == 401:
                self._token = None
                raise ZoomReportsError(
                    "Zoom rejected the access token. Check the Server-to-Server "
                    "credentials. Nothing was changed in Zoom.",
                    kind="auth",
                )
            if response.status_code == 404:
                detail = _safe_detail(body) or "Zoom could not find that record."
                raise ZoomReportsError(detail, kind="not_found")
            if response.status_code != 200:
                detail = _safe_detail(body)
                message = f"Zoom returned HTTP {response.status_code} for a report request."
                if detail:
                    message = f"{message} {detail}"
                raise ZoomReportsError(
                    message + " Nothing was changed in Zoom.",
                    kind="http",
                )
            return body
        raise ZoomReportsError(
            "Zoom's Heavy rate limit blocked the report API after several retries. "
            "Wait a minute and try again. Nothing was changed in Zoom.",
            kind="rate_limit",
        )

    async def _ensure_token(self) -> _CachedToken:
        cached = self._token
        if cached is not None and self._clock() < cached.expires_at - TOKEN_SKEW_SECONDS:
            return cached
        await self._fetch_token()
        if self._token is None:
            raise ZoomReportsError(
                "Zoom did not return an access token. Nothing was changed in Zoom.",
                kind="auth",
            )
        return self._token

    async def _fetch_token(self) -> None:
        _LOG.info("Requesting a Zoom access token")
        url = httpx.URL(TOKEN_URL).copy_with(
            params={
                "grant_type": "account_credentials",
                "account_id": self._account_id,
            }
        )
        response = await self._request(
            "POST",
            url,
            auth=httpx.BasicAuth(self._client_id, self._client_secret),
            headers={"Accept": "application/json"},
        )
        body = _json_object(response)
        token = body.get("access_token")
        if response.status_code != 200 or not isinstance(token, str) or not token:
            _LOG.warning("Zoom token request failed with status %s", response.status_code)
            raise ZoomReportsError(
                "Zoom rejected the Server-to-Server credentials. Check "
                "ZOOM_ACCOUNT_ID, ZOOM_CLIENT_ID, and ZOOM_CLIENT_SECRET. "
                "Nothing was changed in Zoom.",
                kind="auth",
            )
        register_secret(token)
        try:
            expires_in = int(body.get("expires_in") or 3600)
        except (TypeError, ValueError):
            expires_in = 3600
        if expires_in < 0:
            expires_in = 0
        self._token = _CachedToken(
            access_token=token,
            expires_at=self._clock() + expires_in,
            scopes=parse_scope_header(str(body.get("scope") or "")),
            scopes_known="scope" in body,
        )
        _LOG.info("Cached Zoom access token until shortly before it expires")

    def _reject_missing(self, token: _CachedToken, required: list[str]) -> None:
        absent = missing_scopes(
            token.scopes, required, scopes_known=token.scopes_known
        )
        if not absent:
            return
        # Drop the cache so the next call mints a token after a scope is added.
        self._token = None
        raise missing_scope_error(absent)

    async def _request(
        self,
        method: str,
        url: httpx.URL | str,
        *,
        headers: dict[str, str] | None = None,
        auth: httpx.Auth | None = None,
    ) -> httpx.Response:
        assert_read_only(method, url)
        try:
            return await self._http.request(method, url, headers=headers, auth=auth)
        except httpx.HTTPError:
            _LOG.warning("Network error talking to Zoom")
            raise ZoomReportsError(
                "The network call to Zoom failed before a response arrived. "
                "Nothing was changed in Zoom.",
                kind="network",
            ) from None


def _json_object(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except Exception:
        return {}
    if isinstance(body, dict):
        return body
    return {}


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if value < 0:
        return None
    return value


def _is_scope_error(status: int, body: dict) -> bool:
    message = str(body.get("message") or "").lower()
    code = body.get("code")
    if code == 4711 or str(code) == "4711":
        return True
    if "scope" in message:
        return True
    if status in {401, 403} and "permission" in message:
        return True
    return False


def _safe_detail(body: dict) -> str:
    message = str(body.get("message") or "").strip().replace("\n", " ")
    if not message:
        return ""
    message = redact_text(message)
    if len(message) > 240:
        message = message[:240] + "..."
    return message
