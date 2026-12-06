"""Resume Tailor routes — per-job resume from the user's resume bank (rules or AI)."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

router = APIRouter()


def _bad(message: str, http_status: int = 400, **extra):
    return JSONResponse(status_code=http_status, content={"status": "error", "message": message, **extra})


def _job_text(job_id: int) -> dict | None:
    from db import init_db
    conn = init_db()
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    jd = " ".join(str(d.get(k) or "") for k in ("full_content", "content", "description", "desc") if k in d)
    return {"jd": jd, "title": d.get("role") or d.get("title") or "", "company": d.get("company") or ""}


@router.post("/api/resume-tailor/generate")
def api_generate(req: dict):
    from services.resume_tailor import tailor_resume
    jd, title, company = req.get("jd_text") or "", req.get("title") or "", req.get("company") or ""
    if req.get("job_id"):
        job = _job_text(int(req["job_id"]))
        if not job:
            return _bad("Job not found", 404)
        jd = jd or job["jd"]; title = title or job["title"]; company = company or job["company"]
    try:
        pages = int(req.get("pages") or 1)
    except (TypeError, ValueError):
        return _bad("pages must be 1 or 2")
    res = tailor_resume(jd, title=title, company=company, mode=req.get("mode") or "rules", pages=pages)
    if res["status"] != "ok":
        return _bad(res["message"])
    res.pop("pdf_path", None)  # never expose server paths
    return res


@router.get("/api/resume-tailor/file/{folder}/{name}")
def api_file(folder: str, name: str):
    from services.resume_tailor import output_dir
    base = output_dir()
    path = (base / folder / name).resolve()
    if base not in path.parents or path.suffix not in (".pdf", ".tex") or not path.is_file():
        return _bad("File not found", 404)
    media = "application/pdf" if path.suffix == ".pdf" else "text/plain"
    return FileResponse(path, media_type=media, filename=name,
                        content_disposition_type="inline" if path.suffix == ".pdf" else "attachment")


@router.get("/api/resume-tailor/bank")
def api_get_bank():
    from services.resume_tailor import get_bank, get_tailor_settings
    return {"status": "ok", "bank": get_bank(), "settings": get_tailor_settings()}


@router.put("/api/resume-tailor/bank")
def api_save_bank(req: dict):
    from services.resume_tailor import save_bank
    res = save_bank(req.get("bank"))
    return res if res["status"] == "ok" else _bad(res["message"], errors=res.get("errors", []))


@router.put("/api/resume-tailor/settings")
def api_save_settings(req: dict):
    from services.resume_tailor import save_tailor_settings
    res = save_tailor_settings(req or {})
    return res if res["status"] == "ok" else _bad(res["message"])
