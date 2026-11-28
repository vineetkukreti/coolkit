"""Auto-apply API routes — start/stop/status for automated job applications."""

from fastapi import APIRouter
from pydantic import BaseModel

from db import init_db, get_today_quota, get_application_stats
from services.auto_apply import (
    start_auto_apply, stop_auto_apply, get_auto_apply_status, submit_review,
)

router = APIRouter()


class AutoApplyRequest(BaseModel):
    max_applications: int = 30
    review: bool = True  # stop before each LinkedIn submit and wait for the user


class ReviewDecision(BaseModel):
    decision: str  # "submit" | "skip"


@router.post("/api/auto-apply/start")
def api_start_auto_apply(req: AutoApplyRequest):
    from worker_ctx import current_uid
    result = start_auto_apply(max_applications=req.max_applications, user_id=current_uid(), review=req.review)
    if "error" in result:
        return {"status": "error", "message": result["error"]}
    import run_owner; run_owner.claim("auto-apply")
    return result


@router.post("/api/auto-apply/review")
def api_auto_apply_review(req: ReviewDecision):
    # Review gates a LinkedIn Easy Apply submit in the owner's browser.
    from browser_guard import browser_allowed, owner_only_response
    if not browser_allowed():
        return owner_only_response()
    return submit_review(req.decision)


@router.post("/api/auto-apply/stop")
def api_stop_auto_apply():
    import run_owner
    if not run_owner.is_mine("auto-apply"):
        return run_owner.forbidden("auto-apply")
    return stop_auto_apply()


@router.get("/api/auto-apply/status")
def api_auto_apply_status():
    import run_owner
    if not run_owner.is_mine("auto-apply"):
        return run_owner.idle_status("auto-apply")
    return get_auto_apply_status()


@router.get("/api/auto-apply/quota")
def api_auto_apply_quota():
    conn = init_db()
    quota = get_today_quota(conn)
    stats = get_application_stats(conn)
    return {
        "quota": quota,
        "stats": stats,
    }
