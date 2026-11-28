"""Gate for the shared, headful Playwright browser.

There is ONE browser (data/browser_profiles/main) and it holds the legacy
owner's LinkedIn session. Any other account driving it would act as the owner
on LinkedIn, so every endpoint that starts, controls or uses that browser is
restricted to the legacy owner (user_settings.is_legacy_owner()).
"""

from fastapi.responses import JSONResponse

BROWSER_OWNER_ONLY_CODE = "browser_owner_only"
BROWSER_OWNER_ONLY_MESSAGE = (
    "LinkedIn browser automation isn't available on your account yet — "
    "use the browser extension or non-LinkedIn sources."
)


def browser_allowed() -> bool:
    """True only for the legacy owner (whose LinkedIn session the browser holds)."""
    from user_settings import is_legacy_owner
    return is_legacy_owner()


def owner_only_response() -> JSONResponse:
    return JSONResponse(status_code=403, content={
        "status": "error",
        "code": BROWSER_OWNER_ONLY_CODE,
        "message": BROWSER_OWNER_ONLY_MESSAGE,
    })


class BrowserOwnerOnly(Exception):
    """Raised by the `require_browser_owner` dependency; server.py maps it to 403."""


def require_browser_owner() -> None:
    """FastAPI dependency: reject non-owners before the route body runs."""
    if not browser_allowed():
        raise BrowserOwnerOnly()
