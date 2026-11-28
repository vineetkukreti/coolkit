"""Job-search CRM routes: /api/contacts, /api/tasks, /api/interviews, /api/crm/leads.

Thin wrappers over services.crm. Each request opens the caller's per-user DB
(db.init_db resolves it from the current_user_id contextvar) and closes it.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse, Response

from db import init_db
from services import crm

router = APIRouter()


@contextmanager
def _db():
    conn = init_db()
    try:
        yield conn
    finally:
        conn.close()


def _err(code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=code, content={"status": "error", "message": message, "detail": message})


def _run(fn, *args, **kwargs):
    try:
        with _db() as conn:
            return fn(conn, *args, **kwargs)
    except crm.NotFound as e:
        return _err(404, str(e))
    except crm.Invalid as e:
        return _err(400, str(e))


def _ok(result, key):
    if isinstance(result, JSONResponse):
        return result
    return {"status": "ok", key: result}


# ─── Contacts ────────────────────────────────────────────────────────────────

@router.get("/api/contacts")
def api_contacts_list(q: str = "", segment: str = "all"):
    if segment not in crm.SEGMENTS:
        return _err(400, f"segment must be one of: {', '.join(crm.SEGMENTS)}")
    res = _run(crm.list_contacts, q=q, segment=segment)
    return res if isinstance(res, JSONResponse) else {"status": "ok", **res}


@router.post("/api/contacts")
def api_contacts_create(data: dict = Body(...)):
    return _ok(_run(crm.create_contact, data), "contact")


@router.post("/api/contacts/import")
def api_contacts_import():
    res = _run(crm.import_contacts)
    if isinstance(res, JSONResponse):
        return res
    return {"status": "ok", **res,
            "message": f"Imported {res['created']} new contacts ({res['existing']} already existed, {res['linked']} links)"}


@router.get("/api/contacts/{contact_id}")
def api_contacts_get(contact_id: int):
    return _ok(_run(crm.get_contact, contact_id), "contact")


@router.patch("/api/contacts/{contact_id}")
def api_contacts_update(contact_id: int, data: dict = Body(...)):
    return _ok(_run(crm.update_contact, contact_id, data), "contact")


@router.delete("/api/contacts/{contact_id}")
def api_contacts_delete(contact_id: int):
    res = _run(crm.delete_contact, contact_id)
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Contact deleted"}


@router.post("/api/contacts/{contact_id}/interactions")
def api_contacts_log_interaction(contact_id: int, data: dict = Body(...)):
    return _ok(_run(crm.log_interaction, contact_id, data), "contact")


@router.post("/api/contacts/{contact_id}/leads/{lead_id}")
def api_contacts_link(contact_id: int, lead_id: int):
    res = _run(crm.link_contact, lead_id, contact_id)
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Linked"}


@router.delete("/api/contacts/{contact_id}/leads/{lead_id}")
def api_contacts_unlink(contact_id: int, lead_id: int):
    res = _run(crm.unlink_contact, lead_id, contact_id)
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Unlinked"}


# ─── Tasks ───────────────────────────────────────────────────────────────────

@router.get("/api/tasks")
def api_tasks_list(lead_id: int | None = None, contact_id: int | None = None, include_done: bool = True):
    return _ok(_run(crm.list_tasks, lead_id=lead_id, contact_id=contact_id, include_done=include_done), "tasks")


@router.post("/api/tasks")
def api_tasks_create(data: dict = Body(...)):
    return _ok(_run(crm.create_task, data), "task")


@router.patch("/api/tasks/{task_id}")
def api_tasks_update(task_id: int, data: dict = Body(...)):
    return _ok(_run(crm.update_task, task_id, data), "task")


@router.delete("/api/tasks/{task_id}")
def api_tasks_delete(task_id: int):
    res = _run(crm.delete_task, task_id)
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Task deleted"}


# ─── Interviews ──────────────────────────────────────────────────────────────

@router.get("/api/interviews")
def api_interviews_list(start: str | None = None, end: str | None = None, lead_id: int | None = None):
    return _ok(_run(crm.list_interviews, start=start, end=end, lead_id=lead_id), "interviews")


@router.get("/api/interviews/export.ics")
def api_interviews_ics(start: str | None = None, end: str | None = None, id: int | None = None):
    def build(conn):
        items = [crm._interview_row(conn, id)] if id else crm.list_interviews(conn, start=start, end=end)
        return crm.interviews_to_ics(items)
    res = _run(build)
    if isinstance(res, JSONResponse):
        return res
    return Response(content=res, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="interviews.ics"'})


@router.post("/api/interviews")
def api_interviews_create(data: dict = Body(...)):
    return _ok(_run(crm.create_interview, data), "interview")


@router.get("/api/interviews/{iid}")
def api_interviews_get(iid: int):
    return _ok(_run(crm._interview_row, iid), "interview")


@router.patch("/api/interviews/{iid}")
def api_interviews_update(iid: int, data: dict = Body(...)):
    return _ok(_run(crm.update_interview, iid, data), "interview")


@router.delete("/api/interviews/{iid}")
def api_interviews_delete(iid: int):
    res = _run(crm.delete_interview, iid)
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Interview deleted"}


@router.post("/api/interviews/{iid}/prep")
def api_interviews_prep(iid: int):
    """Generate a prep kit with the existing interview-prep AI (services.ai_tools)."""
    from services.ai_tools import interview_prep
    target = _run(crm._interview_row, iid)
    if isinstance(target, JSONResponse):
        return target
    try:
        kit = interview_prep(target.get("company") or "", target.get("role") or "")
    except Exception as e:  # provider/network failure
        return _err(502, f"Interview prep generation failed: {e}")
    if not isinstance(kit, dict) or kit.get("error"):
        return _err(502, (kit or {}).get("error") or "Interview prep generation failed")
    return _ok(_run(crm.save_prep_kit, iid, kit), "interview")


# ─── Application record (CRM view of a pipeline lead) ────────────────────────

@router.get("/api/crm/leads/{lead_id}")
def api_crm_lead(lead_id: int):
    res = _run(crm.lead_crm, lead_id)
    return res if isinstance(res, JSONResponse) else {"status": "ok", **res}


@router.post("/api/crm/leads/{lead_id}/stage")
def api_crm_lead_stage(lead_id: int, data: dict = Body(...)):
    res = _run(crm.move_stage, lead_id, (data.get("stage") or "").lower())
    return res if isinstance(res, JSONResponse) else {"status": "ok", **res, "message": f"Moved to {res['stage']}"}


@router.patch("/api/crm/leads/{lead_id}")
def api_crm_lead_update(lead_id: int, data: dict = Body(...)):
    res = _run(crm.update_lead_details, lead_id, data)
    return res if isinstance(res, JSONResponse) else {"status": "ok", **res}


@router.post("/api/crm/leads/{lead_id}/entries")
def api_crm_lead_entry(lead_id: int, data: dict = Body(...)):
    res = _run(crm.add_lead_entry, lead_id, data.get("kind") or "note", data.get("content") or "")
    return res if isinstance(res, JSONResponse) else {"status": "ok", "message": "Saved"}
