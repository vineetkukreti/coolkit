"""Saved jobs — pipeline leads in the 'saved' stage (no recipient email needed).

All functions take the caller's per-user connection (db.init_db() / the
pipeline route's _get_db()), so data stays in the current user's DB.
"""

from __future__ import annotations

import re
import sqlite3


def normalize_url(url: str) -> str:
    u = (url or "").strip()
    u = re.sub(r"#.*$", "", u)
    u = re.sub(r"[?&](utm_[^=&]+|ref|refId|trackingId)=[^&]*", "", u)
    return u.rstrip("/?&")


def save_job(conn: sqlite3.Connection, job: dict) -> dict:
    title = (job.get("title") or "").strip()
    company = (job.get("company") or "").strip()
    url = normalize_url(job.get("url") or "")
    if not url or not re.match(r"https?://", url):
        return {"status": "error", "message": "A valid job URL (http/https) is required"}
    if not title:
        return {"status": "error", "message": "Job title is required"}

    existing = conn.execute(
        "SELECT id, stage FROM pipeline_leads WHERE job_url = ? ORDER BY id LIMIT 1", (url,)
    ).fetchone()
    if existing:
        return {"status": "ok", "duplicate": True, "lead_id": existing["id"], "stage": existing["stage"],
                "message": f"Already in your pipeline ({existing['stage']})"}

    fit = job.get("fit")
    try:
        fit = float(fit) if fit is not None else None
    except (TypeError, ValueError):
        fit = None
    cur = conn.execute(
        """INSERT INTO pipeline_leads
               (recipient_name, recipient_email, role, company, location, stage, source,
                job_url, platform, fit, description)
           VALUES (?, NULL, ?, ?, ?, 'saved', 'discover', ?, ?, ?, ?)""",
        (company, title, company, (job.get("location") or "").strip(), url,
         (job.get("platform") or "").strip(), fit, (job.get("description") or "")[:5000]),
    )
    lead_id = cur.lastrowid
    conn.execute(
        "INSERT INTO pipeline_events (lead_id, event_type, title, content) VALUES (?, 'saved', ?, ?)",
        (lead_id, "Saved from Discover", f"{title} at {company or 'unknown company'}"),
    )
    conn.commit()
    return {"status": "ok", "duplicate": False, "lead_id": lead_id, "stage": "saved",
            "message": f"Saved {title} to your pipeline"}


def mark_saved_lead_applied(conn: sqlite3.Connection, lead_id: int) -> None:
    """When a saved lead moves to 'applied', record the application so Apply
    stats/journey count it, and link it to the lead (prevents a duplicate lead
    from the applications→pipeline sync)."""
    from db import log_application
    row = conn.execute(
        "SELECT job_url, role, company, location, platform, application_id FROM pipeline_leads WHERE id = ?",
        (lead_id,),
    ).fetchone()
    if not row or not row["job_url"] or row["application_id"]:
        return
    app_id = log_application(conn, row["platform"] or "manual", row["job_url"], row["role"] or "",
                             row["company"] or "", row["location"] or "", status="applied",
                             apply_method="manual")
    if app_id is None:
        found = conn.execute("SELECT id FROM applications WHERE job_url = ?", (row["job_url"],)).fetchone()
        app_id = found["id"] if found else None
    if app_id:
        conn.execute("UPDATE pipeline_leads SET application_id = ? WHERE id = ?", (app_id, lead_id))
        conn.commit()
