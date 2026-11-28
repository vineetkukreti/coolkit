"""Today, Discover and Documents routes. Thin: validate → service → response.

Each request opens the current user's DB via init_db() (per-user through the
current_user_id contextvar set by the auth middleware) and closes it.
"""

from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from db import current_user_id, init_db

router = APIRouter()


def _bad(message: str, code: int = 400):
    return JSONResponse(status_code=code, content={"status": "error", "message": message})


@contextmanager
def _conn():
    conn = init_db()
    try:
        yield conn
    finally:
        conn.close()


# ── Today ────────────────────────────────────────────────────────────────────

@router.get("/api/today/next-actions")
def api_next_actions(group: str = "all", limit: int = 50):
    from services.today import next_actions
    if group not in ("all", "followups", "apply", "prep"):
        return _bad("group must be one of all, followups, apply, prep")
    with _conn() as conn:
        return next_actions(conn, group, max(1, min(limit, 200)))


@router.get("/api/today/summary")
def api_today_summary():
    from services.today import summary
    with _conn() as conn:
        return summary(conn)


# ── Discover ─────────────────────────────────────────────────────────────────

@router.post("/api/discover/why-match")
def api_why_match(req: dict):
    from services.discover import company_signal, why_match
    from user_settings import get_career_profile
    job = req.get("job") if isinstance(req.get("job"), dict) else req
    if not (job.get("title") or job.get("role")):
        return _bad("job.title required")
    res = why_match(job, get_career_profile())
    with _conn() as conn:
        res["company_signal"] = company_signal(conn, job.get("company") or "")
    return res


@router.post("/api/discover/prepare")
def api_prepare(req: dict):
    from services.discover import prepare_application
    job = req.get("job") if isinstance(req.get("job"), dict) else req
    with _conn() as conn:
        res = prepare_application(conn, job)
    if res.get("status") != "ok":
        return _bad(res.get("error") or "Could not prepare application")
    return res


# ── Documents ────────────────────────────────────────────────────────────────

@router.get("/api/documents")
def api_documents():
    from services.documents import list_documents
    from user_settings import get_profile, is_legacy_owner
    variants = None
    if is_legacy_owner():
        from services.resume_selector import list_variants
        variants = list_variants()
    with _conn() as conn:
        return list_documents(conn, get_profile(), variants)


@router.post("/api/documents/upload")
def api_documents_upload(file: UploadFile = File(...), kind: str = Form("other"), role: str = Form("")):
    from services.documents import save_upload
    data = file.file.read()
    with _conn() as conn:
        res = save_upload(conn, current_user_id.get(), file.filename, data, kind, role)
    if "error" in res:
        return _bad(res["error"], res.get("code", 400))
    return {"status": "ok", "message": f"Uploaded {res['name']}", "document": res}


@router.post("/api/documents/resume-version")
def api_documents_save_version(req: dict):
    from services.documents import save_generated_resume
    latex = req.get("latex") or ""
    if not latex.strip():
        return _bad("latex required")
    if len(latex) > 200_000:
        return _bad("Resume too large")
    with _conn() as conn:
        doc_id = save_generated_resume(conn, req.get("role") or "", latex)
    return {"status": "ok", "id": doc_id}


@router.get("/api/documents/{doc_id}/file")
def api_documents_file(doc_id: int):
    from services.documents import get_document
    with _conn() as conn:
        doc = get_document(conn, doc_id)
    if not doc:
        return _bad("Document not found", 404)
    if doc.get("content") is not None and not doc.get("path"):
        fname = f"{(doc.get('name') or 'resume').replace(' ', '_')}.tex"
        return Response(doc["content"], media_type="application/x-tex",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})
    path = Path(doc.get("path") or "")
    if not doc.get("path") or not path.is_file():
        return _bad("File is missing", 404)
    return FileResponse(path, filename=doc["name"])


@router.delete("/api/documents/{doc_id}")
def api_documents_delete(doc_id: int):
    from services.documents import delete_document
    with _conn() as conn:
        ok = delete_document(conn, doc_id)
    if not ok:
        return _bad("Document not found", 404)
    return {"status": "ok", "message": "Document deleted"}
