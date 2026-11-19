"""Errors that are safe to show to a person. They never include secrets."""

from zoom_reports_mcp.scopes import SCOPE_LABELS


class ZoomReportsError(Exception):
    def __init__(self, message: str, *, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


class MissingScopeError(ZoomReportsError):
    def __init__(self, message: str, scopes: list[str]) -> None:
        super().__init__(message, kind="missing_scope")
        self.scopes = scopes


def missing_scope_error(scopes: list[str]) -> MissingScopeError:
    labels = [SCOPE_LABELS.get(scope, scope) for scope in scopes]
    if len(labels) == 1:
        needed = labels[0]
    else:
        needed = "; ".join(labels)
    message = (
        f"The Zoom app token does not include the scope this needs: {needed}. "
        "Add it on the Server-to-Server OAuth app. "
        "If you just added it, run this again so a new token is requested. "
        "Nothing was changed in Zoom."
    )
    return MissingScopeError(message, scopes)


def error_payload(exc: ZoomReportsError) -> dict:
    payload: dict = {"ok": False, "error": exc.kind, "message": str(exc)}
    scopes = getattr(exc, "scopes", None)
    if scopes:
        payload["scopes"] = list(scopes)
    return payload
