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

SECRET_KEY_PATH = Path(__file__).resolve().parent.parent / "data" / ".secret_key"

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
    _invalidate_career_cache()
    return profile


def get_profile_context() -> str:
    """Per-user version of config.get_profile_context() for AI prompts."""
    p = get_profile()
    skills = ", ".join(get_resume_skills().keys())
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
        lines.append(f"Skills: {skills}")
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
    career = get_career_prompt_context()
    lines.append("")
    lines.append("What the candidate is looking for:")
    lines.append(career)
    return "\n".join(lines)


# ─── Search config ──────────────────────────────────────────────────────────
# The four career-related keys (target_roles, domain_keywords, resume_skills,
# active_regions) are now views onto the career profile below; this function is
# kept for backwards compatibility with /api/settings/search-config.

SEARCH_KEYS = ("target_roles", "domain_keywords", "resume_skills", "active_regions",
               "default_location", "max_jobs", "mode")
_SEARCH_TO_CAREER = {"target_roles": "target_roles", "domain_keywords": "domain_keywords",
                     "resume_skills": "skills", "active_regions": "active_regions"}


def get_search_config() -> dict:
    import config as cfg
    if is_legacy_owner():
        base = {
            "default_location": cfg.DEFAULTS.get("location", ""),
            "max_jobs": cfg.DEFAULTS.get("max_jobs", 25),
            "mode": cfg.DEFAULTS.get("mode", "semi"),
        }
    else:
        # Neutral: no owner-specific location or career data.
        base = {"default_location": "", "max_jobs": 25, "mode": "semi"}
    stored = get_setting("search_config")
    if isinstance(stored, dict):
        base.update({k: v for k, v in stored.items()
                     if k in SEARCH_KEYS and k not in _SEARCH_TO_CAREER})
    cp = get_career_profile()
    for skey, ckey in _SEARCH_TO_CAREER.items():
        val = cp.get(ckey)
        base[skey] = dict(val) if isinstance(val, dict) else list(val or [])
    if not base["default_location"] and cp.get("locations"):
        base["default_location"] = cp["locations"][0]
    return base


def save_search_config(updates: dict) -> dict:
    stored = get_setting("search_config") or {}
    stored.update({k: v for k, v in updates.items() if k in SEARCH_KEYS})
    set_setting("search_config", stored)
    # Mirror career keys into the career profile (single source of truth).
    career_updates = {ckey: updates[skey] for skey, ckey in _SEARCH_TO_CAREER.items()
                      if skey in updates}
    if career_updates:
        save_career_profile(career_updates)
    _invalidate_career_cache()
    return get_search_config()


# ─── Career profile ─────────────────────────────────────────────────────────
# What the user is looking for. Drives scoring (smart_filter, ats_scorer,
# fitness), scraper queries, skills intel, email blocklist and LLM prompts.
# New users start BLANK: no domain/role bias; scorers report "needs setup".

SENIORITY_LEVELS = ("", "intern", "entry", "junior", "mid", "senior", "lead",
                    "manager", "director", "executive")
REMOTE_PREFS = ("", "remote", "hybrid", "onsite", "any")
JOB_TYPES = ("full_time", "part_time", "contract", "internship", "temporary", "freelance")

CAREER_LIST_FIELDS = ("target_roles", "domains", "domain_keywords", "locations",
                      "active_regions", "excluded_companies", "job_types",
                      "languages", "sources_enabled", "no_apply_roles")
CAREER_FIELDS = CAREER_LIST_FIELDS + (
    "seniority", "years_experience", "skills", "role_keywords", "remote_pref",
    "min_salary", "salary_currency", "headline", "summary")

# Required for scoring to be meaningful; anything else is "recommended".
CAREER_REQUIRED = ("target_roles", "skills", "locations_or_remote")
CAREER_RECOMMENDED = ("years_experience", "seniority", "domains")


def _blank_career_profile() -> dict:
    return {
        "target_roles": [], "role_keywords": {}, "seniority": "", "years_experience": None,
        "skills": {}, "domains": [], "domain_keywords": [], "locations": [],
        "active_regions": [], "remote_pref": "", "min_salary": 0, "salary_currency": "",
        "excluded_companies": [], "job_types": [], "languages": [], "headline": "",
        "summary": "", "sources_enabled": [], "no_apply_roles": [],
    }


def _legacy_career_profile() -> dict:
    """Owner's career profile, derived from the existing config.py globals so the
    owner's scoring/search behaviour is unchanged. Nothing here is written back."""
    import config as cfg
    p = cfg.PROFILE
    cp = _blank_career_profile()
    loc = p.get("location") or cfg.DEFAULTS.get("location", "")
    cp.update({
        "target_roles": list(cfg.TARGET_ROLES),
        "role_keywords": {k: list(v) for k, v in cfg.ROLE_KEYWORDS.items()},
        "years_experience": p.get("experience_years", 2) or 2,
        "skills": dict(cfg.RESUME_SKILLS),
        # Mirrors the label the old scorer printed ("healthcare/clinical").
        "domains": ["healthcare", "clinical"],
        "domain_keywords": list(cfg.DOMAIN_KEYWORDS),
        "locations": [loc] if loc else [],
        "active_regions": list(cfg.ACTIVE_REGIONS),
        "remote_pref": "any",
        "excluded_companies": [c for c in (p.get("employer", ""),) if c],
        "job_types": ["full_time"],
        "headline": p.get("current_title", ""),
        "summary": p.get("skills_summary", ""),
    })
    cp["_legacy"] = True
    return cp


import threading as _threading
import time as _time

_career_cache: dict = {}
_career_cache_lock = _threading.Lock()
_CAREER_TTL = 5.0  # seconds; per-user DB path keyed, invalidated on save


def _cache_key() -> str:
    uid = db.current_user_id.get()
    path = (db.USERS_DIR / str(uid) / "data.db") if uid is not None else db.DB_PATH
    return f"{uid}|{path}|{os.getenv('COOLKIT_LEGACY_USER_ID', '1')}"


def _invalidate_career_cache() -> None:
    with _career_cache_lock:
        _career_cache.clear()


def get_career_profile() -> dict:
    """Current user's career profile (fresh copy). Includes `_legacy: True` for
    the owner when values come from config.py."""
    key = _cache_key()
    with _career_cache_lock:
        hit = _career_cache.get(key)
        if hit and _time.monotonic() - hit[0] < _CAREER_TTL:
            return copy.deepcopy(hit[1])
    cp = _legacy_career_profile() if is_legacy_owner() else _blank_career_profile()
    # Back-compat: values saved earlier via /api/settings/search-config.
    stored_search = get_setting("search_config")
    if isinstance(stored_search, dict):
        for skey, ckey in _SEARCH_TO_CAREER.items():
            if skey in stored_search:
                cp[ckey] = stored_search[skey]
    stored = get_setting("career_profile")
    if isinstance(stored, dict):
        cp.update({k: v for k, v in stored.items() if k in CAREER_FIELDS})
    cp["_stored"] = isinstance(stored, dict)
    with _career_cache_lock:
        _career_cache[key] = (_time.monotonic(), copy.deepcopy(cp))
    return cp


def _clean_str_list(val, field, errors, max_items=200, max_len=200):
    if val is None:
        return []
    if isinstance(val, str):
        val = [v for v in (x.strip() for x in val.split(",")) if v]
    if not isinstance(val, list):
        errors.append(f"{field}: must be a list of strings")
        return []
    out, seen = [], set()
    for v in val:
        if not isinstance(v, str):
            errors.append(f"{field}: must be a list of strings")
            return []
        v = v.strip()
        if v and len(v) <= max_len and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    if len(out) > max_items:
        errors.append(f"{field}: at most {max_items} items")
    return out


def validate_career_profile(updates: dict) -> tuple[dict, list[str]]:
    """Validate/normalise a partial career profile. Returns (clean, errors)."""
    errors: list[str] = []
    clean: dict = {}
    if not isinstance(updates, dict):
        return {}, ["body must be an object"]
    unknown = [k for k in updates if k not in CAREER_FIELDS]
    if unknown:
        errors.append(f"unknown fields: {', '.join(sorted(unknown))}")
    for f in CAREER_LIST_FIELDS:
        if f in updates:
            clean[f] = _clean_str_list(updates[f], f, errors)
    if "job_types" in clean:
        bad = [j for j in clean["job_types"] if j not in JOB_TYPES]
        if bad:
            errors.append(f"job_types: invalid {bad}; allowed {list(JOB_TYPES)}")
    if "active_regions" in clean:
        import config as cfg
        clean["active_regions"] = [r.lower() for r in clean["active_regions"]]
        bad = [r for r in clean["active_regions"] if r not in cfg.REGIONS]
        if bad:
            errors.append(f"active_regions: invalid {bad}; allowed {list(cfg.REGIONS)}")
    if "sources_enabled" in clean:
        try:
            import config_sources as cs
            known = set(cs.CUSTOM_SOURCES) | set(cs.GENERIC_API_SOURCES) | set(cs.GENERIC_HTML_SOURCES)
            bad = [s for s in clean["sources_enabled"] if s not in known]
            if bad:
                errors.append(f"sources_enabled: unknown sources {bad[:10]}")
        except Exception:
            pass
    if "skills" in updates:
        sk = updates["skills"]
        if isinstance(sk, list):  # allow ["Recruiting", ...] → default weight 3
            sk = {s: 3 for s in sk if isinstance(s, str)}
        if not isinstance(sk, dict):
            errors.append("skills: must be an object {name: weight 1-5} or a list of names")
        else:
            out = {}
            for name, w in sk.items():
                name = str(name).strip().lower()
                if not name:
                    continue
                if isinstance(w, bool) or not isinstance(w, (int, float)) or not 1 <= w <= 5:
                    errors.append(f"skills.{name}: weight must be a number 1-5")
                    continue
                out[name] = int(round(w))
            if len(out) > 300:
                errors.append("skills: at most 300 entries")
            clean["skills"] = out
    if "role_keywords" in updates:
        rk = updates["role_keywords"]
        if not isinstance(rk, dict):
            errors.append("role_keywords: must be an object {role: [aliases]}")
        else:
            clean["role_keywords"] = {str(k).strip(): [a.lower() for a in _clean_str_list(v, f"role_keywords.{k}", errors)]
                                      for k, v in rk.items() if str(k).strip()}
    if "seniority" in updates:
        v = (updates["seniority"] or "").strip().lower()
        if v not in SENIORITY_LEVELS:
            errors.append(f"seniority: must be one of {list(SENIORITY_LEVELS)}")
        clean["seniority"] = v
    if "remote_pref" in updates:
        v = (updates["remote_pref"] or "").strip().lower()
        if v not in REMOTE_PREFS:
            errors.append(f"remote_pref: must be one of {list(REMOTE_PREFS)}")
        clean["remote_pref"] = v
    if "years_experience" in updates:
        v = updates["years_experience"]
        if v in (None, ""):
            clean["years_experience"] = None
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 60:
            errors.append("years_experience: must be a number 0-60 or null")
        else:
            clean["years_experience"] = v
    if "min_salary" in updates:
        v = updates["min_salary"] or 0
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            errors.append("min_salary: must be a non-negative number")
        else:
            clean["min_salary"] = v
    if "salary_currency" in updates:
        v = (updates["salary_currency"] or "").strip().upper()
        if v and not (len(v) == 3 and v.isalpha()):
            errors.append("salary_currency: must be a 3-letter ISO code (e.g. USD, INR)")
        clean["salary_currency"] = v
    for f, limit in (("headline", 200), ("summary", 2000)):
        if f in updates:
            v = updates[f] or ""
            if not isinstance(v, str) or len(v) > limit:
                errors.append(f"{f}: must be a string up to {limit} chars")
            else:
                clean[f] = v.strip()
    return clean, errors


def save_career_profile(updates: dict) -> dict:
    """Validate and persist (partial update). Raises ValueError(errors) on bad input."""
    clean, errors = validate_career_profile(updates)
    if errors:
        raise ValueError(errors)
    stored = get_setting("career_profile")
    if not isinstance(stored, dict):
        stored = {}
    stored.update(clean)
    set_setting("career_profile", stored)
    _invalidate_career_cache()
    return get_career_profile()


def career_completeness(cp: dict | None = None) -> dict:
    """{profile_complete, missing[], recommended_missing[]} for a career profile."""
    cp = cp if cp is not None else get_career_profile()
    missing = []
    if not cp.get("target_roles"):
        missing.append("target_roles")
    if not cp.get("skills"):
        missing.append("skills")
    if not cp.get("locations") and cp.get("remote_pref") not in ("remote", "any"):
        missing.append("locations_or_remote")
    rec = []
    if cp.get("years_experience") in (None, ""):
        rec.append("years_experience")
    if not cp.get("seniority"):
        rec.append("seniority")
    if not cp.get("domains") and not cp.get("domain_keywords"):
        rec.append("domains")
    return {"profile_complete": not missing, "missing": missing, "recommended_missing": rec}


def public_career_profile(cp: dict | None = None) -> dict:
    cp = cp if cp is not None else get_career_profile()
    out = {k: cp.get(k) for k in CAREER_FIELDS}
    out["source"] = ("legacy_config" if cp.get("_legacy") and not cp.get("_stored")
                     else "user" if cp.get("_stored") else "empty")
    return out


# Convenience accessors for scoring/search code.

def get_target_roles() -> list[str]:
    return list(get_career_profile().get("target_roles") or [])


def get_resume_skills() -> dict:
    return dict(get_career_profile().get("skills") or {})


def get_domain_keywords() -> list[str]:
    cp = get_career_profile()
    kws = [k.lower() for k in (cp.get("domain_keywords") or [])]
    # Domains/industries double as keywords when no explicit keywords are set.
    if not kws:
        kws = [d.lower() for d in (cp.get("domains") or [])]
    return kws


def get_role_keywords() -> dict[str, list[str]]:
    """{canonical role: [lowercase aliases]} — target roles always map to themselves."""
    cp = get_career_profile()
    rk = {k: list(v) for k, v in (cp.get("role_keywords") or {}).items()}
    if cp.get("_legacy") and not cp.get("_stored"):
        return rk  # owner: exactly config.ROLE_KEYWORDS (unchanged behaviour)
    for role in cp.get("target_roles") or []:
        aliases = rk.setdefault(role, [])
        if role.lower() not in aliases:
            aliases.insert(0, role.lower())
    return rk


def get_active_regions() -> list[str]:
    return list(get_career_profile().get("active_regions") or [])


def get_excluded_companies() -> list[str]:
    """Lower-cased company names never to apply/email to (incl. current employer)."""
    cp = get_career_profile()
    p = get_profile()
    out = [c.lower() for c in (cp.get("excluded_companies") or [])]
    if p.get("employer") and p["employer"].lower() not in out:
        out.append(p["employer"].lower())
    return out


def get_excluded_domains() -> list[str]:
    p = get_profile()
    cp = get_career_profile()
    out = [c.lower() for c in (cp.get("excluded_companies") or []) if "." in c and " " not in c]
    if p.get("employer_domain"):
        out.append(p["employer_domain"].lower())
    return out


def get_career_prompt_context() -> str:
    """Short block describing what the candidate is looking for, for LLM prompts."""
    cp = get_career_profile()
    lines = []
    if cp.get("headline"):
        lines.append(f"Headline: {cp['headline']}")
    if cp.get("target_roles"):
        lines.append(f"The candidate's target roles: {', '.join(cp['target_roles'])}")
    if cp.get("seniority"):
        lines.append(f"Seniority: {cp['seniority']}")
    if cp.get("years_experience") not in (None, ""):
        lines.append(f"Years of experience: {cp['years_experience']}")
    if cp.get("domains"):
        lines.append(f"Preferred industries/domains: {', '.join(cp['domains'])}")
    if cp.get("skills"):
        top = sorted(cp["skills"].items(), key=lambda kv: -kv[1])[:25]
        lines.append(f"Key skills: {', '.join(k for k, _ in top)}")
    if cp.get("locations") or cp.get("remote_pref"):
        loc = ", ".join(cp.get("locations") or [])
        pref = cp.get("remote_pref") or ""
        lines.append(f"Location preference: {loc}{' | ' if loc and pref else ''}{pref}")
    if cp.get("languages"):
        lines.append(f"Languages: {', '.join(cp['languages'])}")
    if cp.get("summary"):
        lines.append(f"Summary: {cp['summary']}")
    return "\n".join(lines) if lines else "The candidate has not set up a career profile yet."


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
