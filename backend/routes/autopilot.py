"""Autopilot: daily unattended scrape -> apply -> report (owner account only)."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()


def _owner_guard():
    from browser_guard import browser_allowed, owner_only_response
    if not browser_allowed():
        return owner_only_response()
    return None


@router.get("/api/autopilot")
def api_autopilot_status():
    from services.autopilot import get_status
    return {"status": "ok", **get_status()}


@router.put("/api/autopilot")
def api_autopilot_save(req: dict, request: Request):
    if (denied := _owner_guard()):
        return denied
    from routes.settings import _check_settings_token
    _check_settings_token(request)
    from services.autopilot import save_config
    cfg, errors = save_config(req)
    if errors:
        return JSONResponse(status_code=400, content={"status": "error", "message": "; ".join(errors), "errors": errors})
    return {"status": "ok", "message": "Autopilot settings saved", "config": cfg}


@router.post("/api/autopilot/run-now")
def api_autopilot_run_now():
    if (denied := _owner_guard()):
        return denied
    from services.autopilot import run_now
    return run_now(trigger="manual")
