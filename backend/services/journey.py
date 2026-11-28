"""Per-user capabilities and getting-started journey progress.

Everything here reads the current user's own DB (db.init_db() resolves it from
the `current_user_id` contextvar) and per-user settings — no global state.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import db
import user_settings as us

JOURNEY_STEPS = ("profile", "find", "save", "apply", "outreach", "track")


def _resume_uploaded() -> bool:
    raw = (us.get_profile().get("resume_path") or "").strip()
    return bool(raw) and Path(raw).is_file()


def _mailbox_configured() -> bool:
    smtp = us.get_smtp_config()
    return bool(smtp.get("user") and smtp.get("password"))


def get_capabilities() -> dict:
    from browser_guard import browser_allowed
    from services.career_profile import ai_configured
    return {
        "status": "ok",
        "browser_automation": browser_allowed(),
        "mailbox_configured": _mailbox_configured(),
        "ai_configured": ai_configured(),
        "profile_complete": us.career_completeness()["profile_complete"],
        "resume_uploaded": _resume_uploaded(),
    }


def _any(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> bool:
    """True if the query returns a row. Missing tables/columns (older DBs, tables
    created lazily by a service) count as 'no rows'."""
    try:
        return conn.execute(sql, params).fetchone() is not None
    except sqlite3.OperationalError:
        return False


def get_journey() -> dict:
    profile_done = us.career_completeness()["profile_complete"]
    conn = db.init_db()
    try:
        done = {
            "profile": profile_done,
            "find": _any(conn, "SELECT 1 FROM posts LIMIT 1") or _any(conn, "SELECT 1 FROM jobs LIMIT 1"),
            "save": (_any(conn, "SELECT 1 FROM pipeline_leads LIMIT 1")
                     or _any(conn, "SELECT 1 FROM applications WHERE status IN ('pending', 'applied') LIMIT 1")),
            "apply": _any(conn, "SELECT 1 FROM applications WHERE status = 'applied' LIMIT 1"),
            "outreach": _any(conn, "SELECT 1 FROM email_outreach "
                                   "WHERE status IN ('sent', 'replied', 'bounced') OR sent_at IS NOT NULL LIMIT 1"),
            "track": (_any(conn, "SELECT 1 FROM pipeline_leads WHERE stage NOT IN ('applied', 'saved') LIMIT 1")
                      or _any(conn, "SELECT 1 FROM email_outreach WHERE status = 'replied' LIMIT 1")
                      or _any(conn, "SELECT 1 FROM applications WHERE outcome IS NOT NULL LIMIT 1")
                      or _any(conn, "SELECT 1 FROM job_emails WHERE application_id IS NOT NULL LIMIT 1")),
        }
    finally:
        conn.close()
    steps = [{"key": k, "done": bool(done[k])} for k in JOURNEY_STEPS]
    nxt = next((s["key"] for s in steps if not s["done"]), None)
    return {"status": "ok", "steps": steps, "next": nxt,
            "completed": sum(s["done"] for s in steps), "total": len(steps)}
