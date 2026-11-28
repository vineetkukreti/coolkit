"""Apply Studio routes: /api/studio/*. Thin; logic lives in services/apply_studio.py."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from db import init_db
from services import apply_studio as svc

router = APIRouter()

_HTTP = {"not_found": 404, "bad_request": 400, "confirmation_required": 400, "already_applied": 409,
         "busy": 409, "not_easy_apply": 400, "no_snapshot": 404, "no_evidence": 422,
         "browser_owner_only": 403, "browser_not_connected": 409,
         "llm_error": 502, "llm_parse": 502, "llm_empty": 502, "invalid_latex": 502}


def _out(res: dict):
    if res.get("status") == "error":
        code = res.get("code") or "error"
        return JSONResponse(status_code=_HTTP.get(code, 400),
                            content={"status": "error", "code": code, "message": res.get("message", "Request failed")})
    return res


def _with_conn(fn, *args, **kwargs):
    # Fresh per-request connection: init_db() resolves the current user's own DB file.
    conn = init_db()
    try:
        return _out(fn(conn, *args, **kwargs))
    finally:
        conn.close()


@router.post("/api/studio/start")
def api_start(req: dict):
    job_id = req.get("job_id")
    if job_id is not None:
        try:
            job_id = int(job_id)
        except (TypeError, ValueError):
            return _out({"status": "error", "code": "bad_request", "message": "job_id must be a number"})
    return _with_conn(svc.start_from_job, post_id=job_id, url=str(req.get("url") or ""),
                      title=str(req.get("title") or ""), company=str(req.get("company") or ""),
                      location=str(req.get("location") or ""), jd_text=str(req.get("jd_text") or "")[:svc.MAX_JD])


@router.get("/api/studio/{lead_id}")
def api_get(lead_id: int):
    return _with_conn(svc.get_studio, lead_id)


@router.put("/api/studio/{lead_id}")
def api_save(lead_id: int, req: dict):
    return _with_conn(svc.save_state, lead_id, req or {})


@router.get("/api/studio/{lead_id}/match")
def api_match(lead_id: int):
    return _with_conn(svc.analyze_match, lead_id)


@router.post("/api/studio/{lead_id}/resume")
def api_resume(lead_id: int):
    return _with_conn(svc.tailor_resume, lead_id)


@router.post("/api/studio/{lead_id}/cover-letter")
def api_cover(lead_id: int, req: dict):
    return _with_conn(svc.draft_cover_letter, lead_id, tone=str(req.get("tone") or "professional"),
                      refine=str(req.get("refine") or ""))


@router.post("/api/studio/{lead_id}/questions")
def api_questions(lead_id: int, req: dict):
    return _with_conn(svc.prefill_questions, lead_id, str(req.get("text") or ""))


@router.post("/api/studio/{lead_id}/answers")
def api_answers(lead_id: int, req: dict):
    return _with_conn(svc.save_answers, lead_id, req.get("items"))


@router.post("/api/studio/profile-evidence")
def api_profile_evidence(req: dict):
    return _out(svc.add_profile_evidence(str(req.get("text") or "")))


@router.post("/api/studio/{lead_id}/submit")
def api_submit(lead_id: int, req: dict):
    # `confirm` must be the JSON literal true; anything else submits nothing.
    return _with_conn(svc.submit, lead_id, confirm=req.get("confirm") is True,
                      method=str(req.get("method") or "mark_applied"))
