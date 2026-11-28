"""Resume Builder routes — scan own LinkedIn profile, edit snapshot, generate LaTeX resume."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from worker_ctx import current_uid

router = APIRouter()


def _bad(message: str, http_status: int = 400, **extra):
    return JSONResponse(status_code=http_status, content={"status": "error", "message": message, **extra})


@router.post("/api/resume-builder/scan")
def api_scan():
    from browser_guard import browser_allowed, owner_only_response
    if not browser_allowed():  # scans "linkedin.com/in/me" in the owner's browser session
        return owner_only_response()
    from services.resume_builder import start_scan
    res = start_scan(current_uid())
    if res["status"] != "ok":
        return _bad(res["message"], 409, code=res.get("code"))
    return res


@router.get("/api/resume-builder/scan/status")
def api_scan_status():
    from services.resume_builder import get_scan_status
    return {"status": "ok", **get_scan_status(current_uid())}


@router.get("/api/resume-builder/snapshot")
def api_get_snapshot():
    from services.resume_builder import get_latest_snapshot
    snap = get_latest_snapshot()
    if not snap:
        return {"status": "ok", "snapshot": None}
    snap.pop("raw_sections", None)
    return {"status": "ok", **snap}


@router.put("/api/resume-builder/snapshot/{snapshot_id}")
def api_update_snapshot(snapshot_id: int, req: dict):
    from services.resume_builder import update_snapshot
    if not isinstance(req.get("snapshot"), dict):
        return _bad("snapshot object required")
    if not update_snapshot(snapshot_id, req["snapshot"]):
        return _bad("Snapshot not found", 404)
    return {"status": "ok", "message": "Snapshot saved"}


@router.get("/api/resume-builder/roles")
def api_roles():
    from services.resume_builder import role_options
    roles, default = role_options()
    return {"status": "ok", "roles": roles, "default": default}


@router.post("/api/resume-builder/generate")
def api_generate(req: dict):
    from services.resume_builder import generate_resume
    jd = req.get("jd_text") or ""
    if len(jd) > 20000:
        return _bad("Job description too long (max 20,000 characters)")
    focus = req.get("focus_skills")
    if focus is not None and not (isinstance(focus, list) and all(isinstance(x, str) for x in focus)):
        return _bad("focus_skills must be a list of strings")
    res = generate_resume(req.get("role") or "", jd, focus_skills=focus)
    if "error" in res:
        http = 404 if res.get("code") == "no_snapshot" else 400 if "too long" in res["error"] else 502
        return _bad(res["error"], http, code=res.get("code"))
    # Keep every generated version in the user's Documents (role + date).
    try:
        from db import init_db
        from services.documents import save_generated_resume
        conn = init_db()
        try:
            res["document_id"] = save_generated_resume(conn, res.get("role") or "", res.get("latex") or "")
        finally:
            conn.close()
    except Exception as e:  # never fail generation because saving the copy failed
        print(f"[resume-builder] could not save version: {e}")
    return {"status": "ok", **res}
