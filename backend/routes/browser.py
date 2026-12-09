"""Browser control routes — start/stop/login Playwright browser."""

import traceback

from fastapi import APIRouter, Depends, HTTPException

from browser_guard import browser_allowed, require_browser_owner

from services.browser_service import (
    browser_state,
    _run_on_browser_thread,
    _retire_browser_thread,
    _do_start_browser,
    _do_open_login,
    _do_check_login,
    _do_stop_browser,
    _stop_browser,
)

router = APIRouter()


@router.post("/api/browser/start", dependencies=[Depends(require_browser_owner)])
def start_browser():
    """Launch browser and automatically navigate to LinkedIn login."""
    if browser_state["running"]:
        return {"status": "already_running"}
    try:
        browser_state["status"] = "starting"
        _run_on_browser_thread(_do_start_browser)
        return {"status": "ready", "message": "Browser launched with LinkedIn login page."}
    except Exception as e:
        traceback.print_exc()
        browser_state["status"] = "error"
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/browser/login", dependencies=[Depends(require_browser_owner)])
def open_login():
    """Navigate to LinkedIn login page."""
    if not browser_state["running"]:
        raise HTTPException(status_code=400, detail="Browser not running. Start it first.")
    try:
        _run_on_browser_thread(_do_open_login)
        return {"status": "ok", "message": "LinkedIn login page opened."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to open login page: {str(e)[:200]}")


@router.post("/api/browser/check-login", dependencies=[Depends(require_browser_owner)])
def check_login():
    """Check if user is logged into LinkedIn."""
    if not browser_state["running"]:
        return {"logged_in": False}
    try:
        is_logged = _run_on_browser_thread(_do_check_login, timeout=20)
        return {"logged_in": is_logged}
    except Exception:
        return {"logged_in": False}


@router.post("/api/browser/stop", dependencies=[Depends(require_browser_owner)])
def stop_browser():
    """Close browser."""
    try:
        _run_on_browser_thread(_do_stop_browser, timeout=10)
    except Exception:
        _retire_browser_thread()  # never touch Playwright objects off-thread
    return {"status": "stopped"}


@router.get("/api/browser/status")
def browser_status():
    # Non-owners can't use the shared browser (it holds the owner's LinkedIn
    # session); tell the UI so it can hide browser controls. No owner state leaks.
    if not browser_allowed():
        return {"status": "unavailable", "available": False}
    return {
        "available": True,
        "status": browser_state["status"],
        "running": browser_state["running"],
        "logged_in": browser_state["logged_in"],
    }
