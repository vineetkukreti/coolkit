"""Outreach sequences, review queue, guardrails and KPIs (per-user)."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from db import init_db
from services import sequences as seq

router = APIRouter()


def _bad(message: str, http_status: int = 400, **extra):
    return JSONResponse(status_code=http_status, content={"status": "error", "message": message, **extra})


def _result(res: dict):
    if res.get("status") == "error":
        return _bad(res.get("message", "Request failed"), 404 if res.get("code") == "not_found" else 400,
                    code=res.get("code"))
    return res


def _with_conn(fn, *args, **kwargs):
    conn = init_db()
    try:
        seq.ensure_tables(conn)
        return fn(conn, *args, **kwargs)
    finally:
        conn.close()


@router.get("/api/outreach/kpis")
def api_outreach_kpis(days: int = 30):
    days = max(1, min(int(days), 365))
    return {"status": "ok", **_with_conn(seq.outreach_kpis, days)}


@router.get("/api/outreach/guardrails")
def api_get_guardrails():
    return {"status": "ok", "guardrails": seq.get_guardrails(), "suppression": _with_conn(seq.list_suppression)}


@router.put("/api/outreach/guardrails")
def api_save_guardrails(req: dict):
    return _result(seq.save_guardrails(req or {}))


@router.post("/api/outreach/suppression")
def api_add_suppression(req: dict):
    req = req or {}
    return _result(_with_conn(seq.add_suppression, str(req.get("value") or ""), str(req.get("reason") or "manual")))


@router.delete("/api/outreach/suppression/{sid}")
def api_remove_suppression(sid: int):
    return _result(_with_conn(seq.remove_suppression, sid))


@router.get("/api/sequences")
def api_list_sequences():
    return {"status": "ok", "sequences": _with_conn(seq.list_sequences)}


@router.get("/api/sequences/contacts")
def api_sequence_contacts():
    return {"status": "ok", "contacts": _with_conn(seq.list_contacts)}


@router.get("/api/sequences/enrollments")
def api_enrollments(sequence_id: int | None = None):
    return {"status": "ok", "enrollments": _with_conn(seq.list_enrollments, sequence_id)}


@router.post("/api/sequences/enrollments/{enrollment_id}/stop")
def api_stop_enrollment(enrollment_id: int):
    return _result(_with_conn(seq.stop_enrollment, enrollment_id))


@router.post("/api/sequences/run")
def api_run_scheduler():
    """Advance due enrollments now. Drafts go to the review queue unless the sequence auto-sends."""
    return _with_conn(seq.run_scheduler)


@router.get("/api/sequences/queue")
def api_queue(status: str = "pending_review"):
    if status not in ("pending_review", "approved", "open", "sent", "skipped", "blocked", "failed"):
        return _bad("Unknown status")
    return {"status": "ok", "items": _with_conn(seq.list_queue, status)}


@router.post("/api/sequences/queue/{item_id}/approve")
def api_approve(item_id: int, req: dict | None = None):
    req = req or {}
    return _result(_with_conn(seq.approve_queue_item, item_id, req.get("subject"), req.get("body")))


@router.post("/api/sequences/queue/{item_id}/skip")
def api_skip(item_id: int):
    return _result(_with_conn(seq.skip_queue_item, item_id))


@router.post("/api/sequences/preview")
def api_preview_step(req: dict):
    step = {"subject": str(req.get("subject") or ""), "body": str(req.get("body") or "")}
    contact = req.get("contact") or {}
    if not isinstance(contact, dict):
        return _bad("contact must be an object")
    return {"status": "ok", **seq.preview_step(step, contact)}


@router.post("/api/sequences/improve-step")
def api_improve_step(req: dict):
    subject, body = str(req.get("subject") or ""), str(req.get("body") or "")
    if len(subject) > 300 or len(body) > 10000:
        return _bad("Step is too long to improve")
    res = seq.improve_step(subject, body, str(req.get("instruction") or ""))
    if res["status"] != "ok":
        return _bad(res["message"], 502 if res.get("code") == "llm_unavailable" else 400, code=res.get("code"))
    return res


@router.get("/api/sequences/{sequence_id}")
def api_get_sequence(sequence_id: int):
    s = _with_conn(seq.get_sequence, sequence_id)
    if not s:
        return _bad("Sequence not found", 404)
    return {"status": "ok", "sequence": s}


@router.put("/api/sequences/{sequence_id}")
def api_update_sequence(sequence_id: int, req: dict):
    return _result(_with_conn(seq.update_sequence, sequence_id, req or {}))


@router.post("/api/sequences/{sequence_id}/enroll")
def api_enroll(sequence_id: int, req: dict):
    contacts = (req or {}).get("contacts")
    if not isinstance(contacts, list) or not contacts:
        return _bad("Pick at least one contact")
    return _result(_with_conn(seq.enroll, sequence_id, [c for c in contacts if isinstance(c, dict)]))
