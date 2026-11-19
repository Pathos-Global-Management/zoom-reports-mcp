"""Zoom scopes this server knows how to ask for.

The Server-to-Server app is expected to have the participant-report scope.
Listing a user's past meetings needs a second scope that may be added later.
The legacy report:read:admin scope covers both report endpoints.
"""

PARTICIPANTS_SCOPE = "report:read:list_meeting_participants:admin"
MEETINGS_SCOPE = "report:read:user:admin"
LEGACY_REPORT_SCOPE = "report:read:admin"

SCOPE_LABELS = {
    PARTICIPANTS_SCOPE: (
        "View meeting participant reports "
        "(report:read:list_meeting_participants:admin)"
    ),
    MEETINGS_SCOPE: (
        "View meeting reports for a user (report:read:user:admin)"
    ),
}


def parse_scope_header(value: str) -> frozenset[str]:
    return frozenset(part for part in value.replace(",", " ").split() if part)


def missing_scopes(
    granted: frozenset[str], required: list[str], *, scopes_known: bool
) -> list[str]:
    """Return required scopes that are not on the token.

    An empty result means "go ahead". When the token payload did not include
    a scope field, the API response is the source of truth.
    """
    if not scopes_known or LEGACY_REPORT_SCOPE in granted:
        return []
    return [scope for scope in required if scope not in granted]
