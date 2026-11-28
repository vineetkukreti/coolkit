"""Per-user settings: profile, search config, SMTP and AI keys.

Values live in the `user_settings` key/value table of the *current user's*
private DB (resolved by `db.init_db()` via the `current_user_id` contextvar).
Secrets (SMTP password, AI API keys) are Fernet-encrypted at rest with a server
key from env COOLKIT_SECRET_KEY, or `data/.secret_key` (auto-generated, 0600).

Fallback to the legacy global config (config/profile.json, search_config.json,
config/.env / os.environ) only happens for the legacy owner: no user context
(CLI/tests) or uid == COOLKIT_LEGACY_USER_ID (default "1", the first account).
Every other user starts from empty defaults so they never inherit the owner's
profile or credentials.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import db

SECRET_KEY_PATH = Path("data/.secret_key")

SETTINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_settings (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL,
    updated_at  TEXT DEFAULT (datetime('now'))
);
"""

_fernet = None


# ─── Encryption ─────────────────────────────────────────────────────────────

def _get_fernet():
    global _fernet
    if _fernet is not None:
        return _fernet
    from cryptography.fernet import Fernet

    key = os.getenv("COOLKIT_SECRET_KEY", "").strip()
    if not key:
        if SECRET_KEY_PATH.exists():
            key = SECRET_KEY_PATH.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            SECRET_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(SECRET_KEY_PATH), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(key)
    _fernet = Fernet(key.encode() if isinstance(key, str) else key)
    return _fernet


def encrypt(plain: str) -> str:
    return _get_fernet().encrypt(plain.encode()).decode() if plain else ""


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _get_fernet().decrypt(token.encode()).decode()
    except Exception:
        return ""  # wrong/rotated key — treat as unset rather than crash


def mask(secret: str) -> str:
    """Masked preview: never more than the last 4 chars."""
    if not secret:
        return ""
    return "••••" + secret[-4:] if len(secret) > 8 else "••••"


# ─── Raw storage ────────────────────────────────────────────────────────────

def ensure_table(conn):
    conn.executescript(SETTINGS_SCHEMA)


def _conn():
    conn = db.init_db()
    ensure_table(conn)
    return conn


def get_setting(key: str):
    conn = _conn()
    try:
        row = conn.execute("SELECT value_json FROM user_settings WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return None


def set_setting(key: str, value) -> None:
    conn = _conn()
    try:
        conn.execute(
            "INSERT INTO user_settings (key, value_json, updated_at) VALUES (?, ?, datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
            (key, json.dumps(value)),
        )
        conn.commit()
    finally:
        conn.close()


def is_legacy_owner() -> bool:
    uid = db.current_user_id.get()
    if uid is None:
        return True
    return str(uid) == os.getenv("COOLKIT_LEGACY_USER_ID", "1")


# ─── Profile ────────────────────────────────────────────────────────────────

_BLANK_PROFILE = {
    "name": "", "first_name": "", "last_name": "", "email": "", "phone": "",
    "resume_path": "", "location": "", "experience_years": 0,
    "current_title": "", "employer": "", "employer_domain": "",
    "linkedin": "", "github": "", "website": "", "notice_period_days": 30,
    "desired_salary": 0, "current_salary": 0, "require_visa": "No",
    "us_citizenship": "Not Applicable", "willing_to_relocate": "Yes",
    "previously_worked_here": "No", "education_level": "Bachelor's Degree",
    "education": "", "certifications": "None", "skills_summary": "",
    "projects": [], "achievements": [],
    "gender": "Decline to self-identify", "ethnicity": "Decline to self-identify",
    "disability_status": "I don't wish to answer",
    "veteran_status": "I am not a protected veteran",
}


def _default_profile() -> dict:
    if is_legacy_owner():
        import config
        return copy.deepcopy(config.PROFILE)
    # Blank template: none of the owner's data.
    return copy.deepcopy(_BLANK_PROFILE)


def get_profile() -> dict:
    """Current user's profile (a fresh copy — mutate and pass to save_profile)."""
    base = _default_profile()
    stored = get_setting("profile")
    if isinstance(stored, dict):
        base.update(stored)
    return base


def save_profile(updates: dict) -> dict:
    profile = get_profile()
    profile.update({k: v for k, v in updates.items() if v is not None})
    if updates.get("name") and profile.get("name"):
        parts = profile["name"].strip().split()
        profile["first_name"] = parts[0]
        profile["last_name"] = parts[-1] if len(parts) > 1 else ""
    set_setting("profile", profile)
    return profile


def get_profile_context() -> str:
    """Per-user version of config.get_profile_context() for AI prompts."""
    p = get_profile()
    skills = ", ".join(get_search_config()["resume_skills"].keys())
    lines = []
    if p.get("name"):
        lines.append(f"Name: {p['name']}")
    employer = p.get("employer", "")
    if p.get("current_title"):
        exp = f"{p['experience_years']} years as " if p.get("experience_years") else ""
        emp = f" at {employer}" if employer else ""
        lines.append(f"Experience: {exp}{p['current_title']}{emp}")
    if p.get("skills_summary"):
        lines.append(f"Core Stack: {p['skills_summary']}")
    if skills:
        lines.append(f"Technical Skills: {skills}")
    for proj in p.get("projects", []) or []:
        if isinstance(proj, dict) and proj.get("name"):
            desc = proj.get("description", "")
            lines.append(f"Project: {proj['name']} — {desc}" if desc else f"Project: {proj['name']}")
    for ach in p.get("achievements", []) or []:
        if ach:
            lines.append(f"Achievement: {ach}")
    if p.get("education"):
        lines.append(f"Education: {p['education']}")
    if p.get("location"):
        lines.append(f"Location: {p['location']}")
    return "\n".join(lines)


# ─── Search config ──────────────────────────────────────────────────────────

SEARCH_KEYS = ("target_roles", "domain_keywords", "resume_skills", "active_regions",
               "default_location", "max_jobs", "mode")


def get_search_config() -> dict:
    import config as cfg
    if is_legacy_owner():
        base = {
            "target_roles": list(cfg.TARGET_ROLES),
            "domain_keywords": list(cfg.DOMAIN_KEYWORDS),
            "resume_skills": dict(cfg.RESUME_SKILLS),
            "active_regions": list(cfg.ACTIVE_REGIONS),
            "default_location": cfg.DEFAULTS.get("location", ""),
            "max_jobs": cfg.DEFAULTS.get("max_jobs", 25),
            "mode": cfg.DEFAULTS.get("mode", "semi"),
        }
    else:
        base = {
            "target_roles": list(cfg._DEFAULT_TARGET_ROLES),
            "domain_keywords": list(cfg._DEFAULT_DOMAIN_KEYWORDS),
            "resume_skills": dict(cfg._DEFAULT_RESUME_SKILLS),
            "active_regions": list(cfg._DEFAULT_ACTIVE_REGIONS),
            "default_location": "India",
            "max_jobs": 25,
            "mode": "semi",
        }
    stored = get_setting("search_config")
    if isinstance(stored, dict):
        base.update({k: v for k, v in stored.items() if k in SEARCH_KEYS})
    return base


def save_search_config(updates: dict) -> dict:
    stored = get_setting("search_config") or {}
    stored.update({k: v for k, v in updates.items() if k in SEARCH_KEYS})
    set_setting("search_config", stored)
    return get_search_config()


# ─── SMTP ───────────────────────────────────────────────────────────────────

def _env_smtp() -> dict:
    return {
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "port": int(os.getenv("SMTP_PORT", "587") or 587),
        "user": os.getenv("SMTP_USER", ""),
        "password": os.getenv("SMTP_PASSWORD", ""),
        "from_email": os.getenv("FROM_EMAIL", ""),
        "from_name": os.getenv("FROM_NAME", ""),
    }


def get_smtp_config() -> dict:
    """Decrypted SMTP config for sending. Never return this from an API."""
    stored = get_setting("smtp")
    if isinstance(stored, dict):
        return {
            "host": stored.get("host") or "smtp.gmail.com",
            "port": int(stored.get("port") or 587),
            "user": stored.get("user", ""),
            "password": decrypt(stored.get("password_enc", "")),
            "from_email": stored.get("from_email", ""),
            "from_name": stored.get("from_name", ""),
        }
    if is_legacy_owner():
        return _env_smtp()
    return {"host": "smtp.gmail.com", "port": 587, "user": "", "password": "",
            "from_email": "", "from_name": ""}


def save_smtp_config(host, port, user, password, from_email, from_name) -> None:
    stored = get_setting("smtp")
    if not isinstance(stored, dict):
        stored = {}
    stored.update({"host": host, "port": int(port), "user": user,
                   "from_email": from_email, "from_name": from_name})
    if password:
        stored["password_enc"] = encrypt(password)
    elif "password_enc" not in stored and is_legacy_owner():
        # Owner editing non-secret fields keeps their existing .env password.
        stored["password_enc"] = encrypt(os.getenv("SMTP_PASSWORD", ""))
    set_setting("smtp", stored)


def get_imap_config() -> dict:
    smtp = get_smtp_config()
    if is_legacy_owner() and get_setting("smtp") is None:
        user = os.getenv("IMAP_USER", "") or smtp["user"]
        password = os.getenv("IMAP_PASSWORD", "") or smtp["password"]
    else:
        user, password = smtp["user"], smtp["password"]
    return {"host": os.getenv("IMAP_HOST", "imap.gmail.com"),
            "port": int(os.getenv("IMAP_PORT", "993") or 993),
            "user": user, "password": password}


# ─── AI keys ────────────────────────────────────────────────────────────────

_AI_ENV = {"gemini": "GEMINI_API_KEY", "nvidia": "NVIDIA_API_KEY"}


def get_ai_key(name: str) -> str:
    stored = get_setting("ai_keys")
    if isinstance(stored, dict) and stored.get(f"{name}_enc"):
        return decrypt(stored[f"{name}_enc"])
    if is_legacy_owner():
        return os.getenv(_AI_ENV[name], "")
    return ""


def get_nvidia_model() -> str:
    stored = get_setting("ai_keys")
    if isinstance(stored, dict) and stored.get("nvidia_model"):
        return stored["nvidia_model"]
    return os.getenv("NVIDIA_MODEL", "minimaxai/minimax-m3.1-flash")


def save_ai_key(name: str, key: str, model: str | None = None) -> None:
    if name not in _AI_ENV:
        raise ValueError(f"unknown AI provider {name!r}")
    stored = get_setting("ai_keys")
    if not isinstance(stored, dict):
        stored = {}
    stored[f"{name}_enc"] = encrypt(key)
    if model:
        stored[f"{name}_model"] = model
    set_setting("ai_keys", stored)
