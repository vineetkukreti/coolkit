"""Settings routes — profile, SMTP, Gemini, resume upload, test email."""

import json
import os
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Request
from pydantic import BaseModel

import user_settings as us
from services.email_service import _send_email_smtp

router = APIRouter()

# ───────────────────────────────────────────────
# Settings token protection
# ───────────────────────────────────────────────

SETTINGS_TOKEN = os.getenv("SETTINGS_TOKEN", "")


def _check_settings_token(request: Request):
    """If SETTINGS_TOKEN is set, require it as X-Settings-Token header."""
    if not SETTINGS_TOKEN:
        return  # Local dev — no protection needed
    token = request.headers.get("X-Settings-Token", "")
    if token != SETTINGS_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid or missing settings token")


# ───────────────────────────────────────────────
# Thread-local DB connection
# ───────────────────────────────────────────────
from db import init_db

_local = threading.local()


def _get_db():
    # Honor an explicitly-set connection (used directly by tests).
    override = getattr(_local, 'conn', None)
    if override is not None:
        return override
    # Otherwise keep one connection per user PER THREAD. Thread-local keeps each
    # connection confined to one thread (SQLite-safe); keying by user id stops a
    # pooled thread from serving user B with the connection it opened for user A.
    from db import current_user_id
    uid = current_user_id.get()
    cache = getattr(_local, 'by_user', None)
    if cache is None:
        cache = _local.by_user = {}
    conn = cache.get(uid)
    if conn is None:
        conn = cache[uid] = init_db()
    return conn


# ───────────────────────────────────────────────
# .env helpers
# ───────────────────────────────────────────────

ENV_PATH = Path("config/.env")


def _read_env() -> dict:
    """Read .env as key-value dict."""
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _write_env(env: dict):
    """Write dict back to .env file."""
    lines = []
    for k, v in env.items():
        lines.append(f"{k}={v}")
    ENV_PATH.write_text("\n".join(lines) + "\n")


def _update_env(**kwargs):
    """Update specific keys in .env, preserving others."""
    env = _read_env()
    env.update(kwargs)
    _write_env(env)


# ───────────────────────────────────────────────
# Pydantic models
# ───────────────────────────────────────────────

class ProfileUpdate(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    website: str = ""
    location: str = ""
    current_title: str = ""
    employer: str = ""
    employer_domain: str = ""
    experience_years: int = 0
    notice_period_days: int = 30
    resume_path: str = ""
    skills_summary: str = ""
    education: str = ""
    education_level: str = "Bachelor's Degree"
    certifications: str = "None"
    projects: list = []
    achievements: list = []
    desired_salary: int = 0
    current_salary: int = 0
    require_visa: str = "No"
    us_citizenship: str = "Not Applicable"
    willing_to_relocate: str = "Yes"
    previously_worked_here: str = "No"
    gender: str = "Decline to self-identify"
    ethnicity: str = "Decline to self-identify"
    disability_status: str = "I don't wish to answer"
    veteran_status: str = "I am not a protected veteran"


class SmtpUpdate(BaseModel):
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    from_email: str = ""
    from_name: str = ""


class NvidiaUpdate(BaseModel):
    api_key: str
    model: str = "minimaxai/minimax-m3.1-flash"


class GeminiUpdate(BaseModel):
    api_key: str


# ───────────────────────────────────────────────
# Endpoints
# ───────────────────────────────────────────────

@router.get("/api/profile")
def get_profile():
    return us.get_profile()


@router.get("/api/settings/all")
def api_get_all_settings():
    """Get all configurable settings for the current user. Secrets are masked."""
    smtp = us.get_smtp_config()
    imap = us.get_imap_config()
    nvidia_key = us.get_ai_key("nvidia")
    gemini_key = us.get_ai_key("gemini")
    career = us.get_career_profile()
    return {
        "profile": us.get_profile(),
        "career_profile_status": us.career_completeness(career),
        "smtp": {
            "smtp_host": smtp["host"],
            "smtp_port": int(smtp["port"]),
            "smtp_user": smtp["user"],
            "smtp_password_set": bool(smtp["password"]),
            "from_email": smtp["from_email"],
            "from_name": smtp["from_name"],
        },
        "nvidia": {
            "api_key_set": bool(nvidia_key),
            "api_key_preview": us.mask(nvidia_key),
            "model": us.get_nvidia_model(),
        },
        "gemini": {
            "api_key_set": bool(gemini_key),
            "api_key_preview": us.mask(gemini_key),
        },
        "imap": {
            "imap_host": imap["host"],
            "imap_port": str(imap["port"]),
            "imap_configured": bool(imap["user"] and imap["password"]),
        },
    }


@router.post("/api/settings/profile")
def api_save_profile(req: ProfileUpdate, request: Request):
    """Save the current user's profile (per-user DB)."""
    _check_settings_token(request)
    us.save_profile(req.model_dump(exclude_unset=True))
    return {"status": "ok", "message": "Profile saved"}


@router.post("/api/settings/smtp")
def api_save_smtp(req: SmtpUpdate, request: Request):
    """Save the current user's SMTP settings (password encrypted at rest)."""
    _check_settings_token(request)
    us.save_smtp_config(req.smtp_host, req.smtp_port, req.smtp_user,
                        req.smtp_password, req.from_email, req.from_name)
    return {"status": "ok", "message": "SMTP config saved"}


@router.post("/api/settings/gemini")
def api_save_gemini(req: GeminiUpdate, request: Request):
    """Save the current user's Gemini API key (encrypted at rest)."""
    _check_settings_token(request)
    us.save_ai_key("gemini", req.api_key)
    return {"status": "ok", "message": "Gemini API key saved"}


@router.post("/api/settings/nvidia")
def api_save_nvidia(req: NvidiaUpdate, request: Request):
    """Save the current user's NVIDIA API key (encrypted) and model."""
    _check_settings_token(request)
    us.save_ai_key("nvidia", req.api_key, model=req.model)
    return {"status": "ok", "message": "NVIDIA API settings saved"}


@router.get("/api/settings/search-config")
def api_get_search_config():
    """Get the current user's search configuration."""
    from config import REGIONS
    cfg = us.get_search_config()
    return {**cfg, "available_regions": list(REGIONS.keys())}


@router.post("/api/settings/search-config")
def api_save_search_config(req: dict, request: Request):
    """Save the current user's search configuration (per-user DB)."""
    _check_settings_token(request)
    us.save_search_config(req)
    return {"status": "ok", "message": "Search config saved"}


# ─── Career profile (what the user is looking for) ─────────────────────────

@router.get("/api/settings/career-profile")
def api_get_career_profile():
    """Current user's career profile + completeness (profile_complete, missing)."""
    from services.career_profile import get_career_profile_response
    return get_career_profile_response()


@router.put("/api/settings/career-profile")
def api_put_career_profile(req: dict, request: Request):
    """Partial update; validates every field. 400 with `errors` on bad input."""
    _check_settings_token(request)
    from fastapi.responses import JSONResponse
    from services.career_profile import update_career_profile
    result = update_career_profile(req)
    if result["status"] != "ok":
        return JSONResponse(status_code=400, content=result)
    return result


class CareerSuggestRequest(BaseModel):
    resume_text: str | None = None


@router.post("/api/settings/career-profile/suggest-from-resume")
def api_suggest_career_profile(req: CareerSuggestRequest | None = None):
    """LLM suggestions from the uploaded resume (or `resume_text`). Not saved."""
    from fastapi.responses import JSONResponse
    from services.career_profile import suggest_from_resume
    result = suggest_from_resume(req.resume_text if req else None)
    if result["status"] != "ok":
        return JSONResponse(status_code=400, content=result)
    return result


@router.post("/api/settings/test-email")
def api_test_email():
    """Send a test email to verify SMTP config works."""
    smtp = us.get_smtp_config()
    if not smtp["password"]:
        raise HTTPException(status_code=400, detail="SMTP password not configured")
    try:
        _send_email_smtp(
            smtp["from_email"],
            "coolkit — SMTP Test",
            "This is a test email from coolkit.\n\nYour SMTP configuration is working correctly.\n\nYou can now send cold outreach emails from the Email tab.",
        )
        return {"status": "ok", "message": f"Test email sent to {smtp['from_email']}"}
    except Exception as e:
        print(f"Error in /api/settings/test-email: {e}")
        raise HTTPException(status_code=500, detail="Failed to send test email. Check SMTP configuration.")


@router.post("/api/settings/upload-resume")
def api_upload_resume(file: UploadFile = File(...)):
    """Upload a resume PDF. Saves to assets/ and updates profile."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    # Sanitize filename to prevent path traversal
    safe_filename = Path(file.filename).name
    from db import current_user_id
    import db as _db
    uid = current_user_id.get()
    # Per-user resume dir so users can't overwrite each other's same-named file.
    dest_dir = (_db.USERS_DIR / str(uid) / "resumes") if uid is not None else Path("assets")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / safe_filename
    content = file.file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large. Max 10MB.")
    dest.write_bytes(content)

    us.save_profile({"resume_path": str(dest)})

    size_kb = len(content) / 1024
    return {
        "status": "ok",
        "message": f"Resume uploaded: {safe_filename} ({size_kb:.0f} KB)",
        "filename": safe_filename,
        "path": str(dest),
    }


@router.get("/api/settings/resume-status")
def api_resume_status():
    """Check if resume file exists."""
    raw = (us.get_profile().get("resume_path") or "").strip()
    path = Path(raw)
    # Path("") resolves to the cwd, so an empty path must not count as uploaded.
    exists = bool(raw) and path.is_file()
    return {
        "exists": exists,
        "filename": path.name if exists else None,
        "path": str(path) if exists else None,
        "size_kb": round(path.stat().st_size / 1024) if exists else 0,
    }
