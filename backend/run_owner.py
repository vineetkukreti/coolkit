"""Tracks which user started each shared background run (scraper, auto-apply,
daily cycle) so other accounts can't stop it or see its status.

The run state itself is still process-global (one run at a time); this only
guards who may control/observe it until that state becomes per-user.
"""

import threading

from db import current_user_id

_lock = threading.Lock()
_owners: dict[str, object] = {}


def claim(kind: str) -> None:
    with _lock:
        _owners[kind] = current_user_id.get()


def owner(kind: str):
    with _lock:
        return _owners.get(kind)


def is_mine(kind: str) -> bool:
    """True when no run was recorded yet, or the current user started it."""
    o = owner(kind)
    return o is None or o == current_user_id.get()


def forbidden(kind: str):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=403, content={
        "status": "error", "code": "run_not_yours",
        "message": f"This {kind} run was started by another account.",
    })


def idle_status(kind: str) -> dict:
    """What another account sees instead of someone else's run."""
    return {"status": "idle", "running": False, "is_running": False,
            "busy_other_user": True, "message": f"Another {kind} run is in progress."}
