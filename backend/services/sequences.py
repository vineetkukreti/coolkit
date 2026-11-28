"""Outreach sequences: per-user multi-step email sequences with server-side guardrails.

Everything here lives in the current user's private DB (``db.init_db()`` resolves
it from the ``current_user_id`` contextvar), so no table carries a user id.

Model
-----
- ``outreach_sequences``   one row per sequence (seeded per user on first read).
- ``sequence_steps``       ordered steps: ``email`` | ``wait`` (business days) | ``stop_if_replied``.
- ``sequence_enrollments`` one row per (sequence, recipient); tracks the cursor.
- ``sequence_queue``       rendered emails. ``pending_review`` by default; sent only
                           after approval, or straight away when the sequence has
                           ``auto_send`` explicitly enabled.
- ``outreach_suppression`` emails or domains that must never be emailed
                           (bounce / unsubscribe / manual).

Guardrails (``check_guardrails``) run on every send path in this module:
suppression list, the user's own ``employer_domain``, skip weekends, sending
window in the user's timezone, and a daily cap counted over all sends
(``email_outreach``) for the user's mailbox.

Any reply or bounce from a recipient stops their enrollment, regardless of
whether the sequence has an explicit ``stop_if_replied`` step.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

TS_FMT = "%Y-%m-%d %H:%M:%S"

SCHEMA = """
CREATE TABLE IF NOT EXISTS outreach_sequences (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    seed_key    TEXT UNIQUE,
    name        TEXT NOT NULL,
    description TEXT DEFAULT '',
    auto_send   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sequence_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sequence_id INTEGER NOT NULL REFERENCES outreach_sequences(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    step_type   TEXT NOT NULL CHECK(step_type IN ('email', 'wait', 'stop_if_replied')),
    wait_days   INTEGER DEFAULT 0,
    subject     TEXT DEFAULT '',
    body        TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sequence_enrollments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sequence_id     INTEGER NOT NULL REFERENCES outreach_sequences(id) ON DELETE CASCADE,
    recipient_email TEXT NOT NULL,
    recipient_name  TEXT DEFAULT '',
    company         TEXT DEFAULT '',
    role            TEXT DEFAULT '',
    lead_id         INTEGER,
    status          TEXT NOT NULL DEFAULT 'active',
    current_step    INTEGER NOT NULL DEFAULT 0,
    next_run_at     TEXT,
    first_outreach_id INTEGER,
    stop_reason     TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now')),
    UNIQUE(sequence_id, recipient_email)
);
CREATE TABLE IF NOT EXISTS sequence_queue (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    enrollment_id   INTEGER NOT NULL REFERENCES sequence_enrollments(id) ON DELETE CASCADE,
    step_id         INTEGER,
    recipient_email TEXT NOT NULL,
    subject         TEXT,
    body            TEXT,
    status          TEXT NOT NULL DEFAULT 'pending_review',
    reason          TEXT,
    outreach_id     INTEGER,
    created_at      TEXT DEFAULT (datetime('now')),
    sent_at         TEXT
);
CREATE TABLE IF NOT EXISTS outreach_suppression (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    value      TEXT NOT NULL UNIQUE,
    reason     TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_seq_enroll_due ON sequence_enrollments(status, next_run_at);
CREATE INDEX IF NOT EXISTS idx_seq_queue_status ON sequence_queue(status);
"""

STEP_TYPES = ("email", "wait", "stop_if_replied")
QUEUE_OPEN = ("pending_review", "approved")
VARIABLES = ("first_name", "company", "role")

# Seeded per user. Profile-neutral: no names, employers or domains.
SEED_SEQUENCES = [
    {
        "seed_key": "hiring_manager_cold",
        "name": "Hiring manager cold",
        "description": "First contact with the person who owns the role.",
        "steps": [
            {"step_type": "email", "subject": "{role} at {company}",
             "body": "Hi {first_name},\n\nI saw that {company} is hiring for {role}. I've done closely related work "
                     "and would value 15 minutes to hear what the team needs most.\n\nThanks,"},
            {"step_type": "wait", "wait_days": 3},
            {"step_type": "stop_if_replied"},
            {"step_type": "email", "subject": "Re: {role} at {company}",
             "body": "Hi {first_name},\n\nFollowing up in case this got buried. Happy to share a short summary of "
                     "relevant work if that helps.\n\nThanks,"},
            {"step_type": "wait", "wait_days": 5},
            {"step_type": "stop_if_replied"},
            {"step_type": "email", "subject": "Re: {role} at {company}",
             "body": "Hi {first_name},\n\nLast note from me on this. If {role} is filled or you're not the right "
                     "person, a quick pointer would be much appreciated.\n\nThanks,"},
        ],
    },
    {
        "seed_key": "recruiter_warm",
        "name": "Recruiter warm",
        "description": "Recruiter you've already been in touch with.",
        "steps": [
            {"step_type": "email", "subject": "Following up on {role}",
             "body": "Hi {first_name},\n\nThanks again for the earlier conversation. I'm still very interested in "
                     "{role} at {company}. Is there anything else you need from me?\n\nThanks,"},
            {"step_type": "wait", "wait_days": 4},
            {"step_type": "stop_if_replied"},
            {"step_type": "email", "subject": "Re: Following up on {role}",
             "body": "Hi {first_name},\n\nChecking in on next steps for {role}. Happy to work around your "
                     "schedule.\n\nThanks,"},
        ],
    },
    {
        "seed_key": "referral_ask",
        "name": "Referral ask",
        "description": "Ask someone at the company to refer you.",
        "steps": [
            {"step_type": "email", "subject": "Quick question about {role} at {company}",
             "body": "Hi {first_name},\n\nI'm applying for {role} at {company}. If you think I'd be a fit, would you "
                     "be open to referring me? I can send a short blurb and my resume to make it easy.\n\nThanks,"},
            {"step_type": "wait", "wait_days": 5},
            {"step_type": "stop_if_replied"},
            {"step_type": "email", "subject": "Re: Quick question about {role} at {company}",
             "body": "Hi {first_name},\n\nNo pressure at all, just bumping this in case it slipped by.\n\nThanks,"},
        ],
    },
    {
        "seed_key": "post_interview_thank_you",
        "name": "Post-interview thank-you",
        "description": "Thank-you note after an interview, then one check-in.",
        "steps": [
            {"step_type": "email", "subject": "Thank you, {role} interview",
             "body": "Hi {first_name},\n\nThank you for your time today. I enjoyed learning about the team at "
                     "{company} and I'm excited about {role}.\n\nBest,"},
            {"step_type": "wait", "wait_days": 5},
            {"step_type": "stop_if_replied"},
            {"step_type": "email", "subject": "Re: Thank you, {role} interview",
             "body": "Hi {first_name},\n\nChecking in on the timeline for {role}. Happy to provide anything else "
                     "you need.\n\nBest,"},
        ],
    },
]

DEFAULT_GUARDRAILS = {
    "daily_cap": 20,
    "window_start": "09:00",
    "window_end": "17:00",
    "timezone": "UTC",
    "skip_weekends": True,
}


# ─── Helpers ────────────────────────────────────────────────────────────────

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ts(d: datetime) -> str:
    return d.strftime(TS_FMT)


def _parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("T", " ").split(".")[0])
    except ValueError:
        return None


def _domain(email: str) -> str:
    return (email or "").rsplit("@", 1)[-1].strip().lower() if "@" in (email or "") else ""


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def add_business_days(start: datetime, days: int) -> datetime:
    """Advance ``days`` business days (Mon-Fri), keeping the time of day."""
    d = start
    left = max(0, int(days or 0))
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


def first_name_of(name: str) -> str:
    parts = (name or "").strip().split()
    return parts[0].capitalize() if parts else ""


def render(template: str, ctx: dict) -> tuple[str, list[str]]:
    """Fill {first_name}, {company}, {role}. Returns (text, missing variable names)."""
    missing: list[str] = []
    fallbacks = {"first_name": "there", "company": "your company", "role": "the role"}

    def repl(m):
        key = m.group(1)
        val = (ctx.get(key) or "").strip()
        if not val:
            if key not in missing:
                missing.append(key)
            return fallbacks[key]
        return val

    return re.sub(r"\{(first_name|company|role)\}", repl, template or ""), missing


# ─── Guardrails ─────────────────────────────────────────────────────────────

def _validate_hhmm(v: str) -> bool:
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v or ""))


def get_guardrails() -> dict:
    from user_settings import get_setting, get_profile
    g = dict(DEFAULT_GUARDRAILS)
    stored = get_setting("outreach_guardrails")
    if isinstance(stored, dict):
        g.update({k: stored[k] for k in DEFAULT_GUARDRAILS if k in stored})
    # Read-only here: managed in the user's profile.
    g["employer_domain"] = (get_profile().get("employer_domain") or "").strip().lower()
    return g


def save_guardrails(updates: dict) -> dict:
    from user_settings import set_setting
    current = get_guardrails()
    errors = []
    out = {k: current[k] for k in DEFAULT_GUARDRAILS}
    if "daily_cap" in updates:
        try:
            cap = int(updates["daily_cap"])
            if not 1 <= cap <= 500:
                raise ValueError
            out["daily_cap"] = cap
        except (TypeError, ValueError):
            errors.append("Daily cap must be a whole number between 1 and 500")
    for k in ("window_start", "window_end"):
        if k in updates:
            if _validate_hhmm(str(updates[k])):
                out[k] = str(updates[k])
            else:
                errors.append(f"{k.replace('_', ' ').capitalize()} must be HH:MM")
    if "timezone" in updates:
        try:
            ZoneInfo(str(updates["timezone"]))
            out["timezone"] = str(updates["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            errors.append("Unknown timezone")
    if "skip_weekends" in updates:
        out["skip_weekends"] = bool(updates["skip_weekends"])
    if not errors and out["window_start"] >= out["window_end"]:
        errors.append("Sending window must start before it ends")
    if errors:
        return {"status": "error", "message": "; ".join(errors)}
    set_setting("outreach_guardrails", out)
    return {"status": "ok", "guardrails": get_guardrails()}


def is_suppressed(conn: sqlite3.Connection, email: str) -> str | None:
    """Return the suppression reason if the email (or its domain) is suppressed."""
    ensure_tables(conn)
    email = (email or "").strip().lower()
    row = conn.execute(
        "SELECT reason FROM outreach_suppression WHERE value = ? OR value = ?",
        (email, _domain(email)),
    ).fetchone()
    if row:
        return row[0]
    bounced = conn.execute(
        "SELECT 1 FROM email_outreach WHERE LOWER(recipient_email) = ? "
        "AND (status = 'bounced' OR error_type = 'bounced') LIMIT 1",
        (email,),
    ).fetchone()
    return "bounce" if bounced else None


def sent_today(conn: sqlite3.Connection, now_utc: datetime, tz: ZoneInfo) -> int:
    local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = start_utc + timedelta(days=1)
    row = conn.execute(
        "SELECT COUNT(*) FROM email_outreach WHERE sent_at >= ? AND sent_at < ? "
        "AND status IN ('sent', 'replied', 'bounced')",
        (_ts(start_utc), _ts(end_utc)),
    ).fetchone()
    return int(row[0] or 0)


def check_guardrails(conn: sqlite3.Connection, email: str, now_utc: datetime | None = None,
                     guardrails: dict | None = None) -> dict:
    """Server-side send gate. ``{ok, code, reason, retryable}``.

    Non-retryable codes (suppressed, own_domain, invalid) stop the enrollment;
    retryable ones (weekend, outside_window, daily_cap) defer the send.
    """
    g = guardrails or get_guardrails()
    now_utc = now_utc or _utcnow()
    email = (email or "").strip().lower()
    if "@" not in email:
        return {"ok": False, "code": "invalid", "reason": "Not a valid email address", "retryable": False}
    reason = is_suppressed(conn, email)
    if reason:
        return {"ok": False, "code": "suppressed", "retryable": False,
                "reason": f"Address is on your suppression list ({reason})"}
    own = (g.get("employer_domain") or "").strip().lower().lstrip("@")
    dom = _domain(email)
    if own and (dom == own or dom.endswith("." + own)):
        return {"ok": False, "code": "own_domain", "retryable": False,
                "reason": "Never emails your own employer's domain"}
    try:
        tz = ZoneInfo(g.get("timezone") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    if g.get("skip_weekends", True) and local.weekday() >= 5:
        return {"ok": False, "code": "weekend", "retryable": True, "reason": "Weekend: sending is paused"}
    hhmm = local.strftime("%H:%M")
    if not (g.get("window_start", "00:00") <= hhmm < g.get("window_end", "23:59")):
        return {"ok": False, "code": "outside_window", "retryable": True,
                "reason": f"Outside sending window {g.get('window_start')}-{g.get('window_end')} {tz.key}"}
    cap = int(g.get("daily_cap") or 0)
    if cap and sent_today(conn, now_utc, tz) >= cap:
        return {"ok": False, "code": "daily_cap", "retryable": True,
                "reason": f"Daily cap of {cap} emails reached"}
    return {"ok": True, "code": "ok", "reason": "", "retryable": False}


def list_suppression(conn) -> list[dict]:
    ensure_tables(conn)
    return [dict(r) for r in conn.execute(
        "SELECT id, value, reason, created_at FROM outreach_suppression ORDER BY created_at DESC, id DESC")]


def add_suppression(conn, value: str, reason: str = "manual") -> dict:
    ensure_tables(conn)
    v = (value or "").strip().lower().lstrip("@")
    if not v or (" " in v) or ("." not in v):
        return {"status": "error", "message": "Enter an email address or domain"}
    if reason not in ("manual", "bounce", "unsubscribe"):
        reason = "manual"
    conn.execute("INSERT OR IGNORE INTO outreach_suppression (value, reason) VALUES (?, ?)", (v, reason))
    # Stop any active enrollment that now matches.
    for e in conn.execute("SELECT id, recipient_email FROM sequence_enrollments WHERE status IN ('active','awaiting_review')"):
        em = (e["recipient_email"] or "").lower()
        if em == v or _domain(em) == v:
            _stop(conn, e["id"], "suppressed")
    conn.commit()
    return {"status": "ok", "message": f"{v} will not be emailed"}


def remove_suppression(conn, sid: int) -> dict:
    ensure_tables(conn)
    cur = conn.execute("DELETE FROM outreach_suppression WHERE id = ?", (sid,))
    conn.commit()
    if not cur.rowcount:
        return {"status": "error", "message": "Not found", "code": "not_found"}
    return {"status": "ok"}


# ─── Sequences CRUD ─────────────────────────────────────────────────────────

def seed_sequences(conn) -> None:
    ensure_tables(conn)
    for seq in SEED_SEQUENCES:
        if conn.execute("SELECT 1 FROM outreach_sequences WHERE seed_key = ?", (seq["seed_key"],)).fetchone():
            continue
        sid = conn.execute(
            "INSERT INTO outreach_sequences (seed_key, name, description) VALUES (?, ?, ?)",
            (seq["seed_key"], seq["name"], seq["description"]),
        ).lastrowid
        _write_steps(conn, sid, seq["steps"])
    conn.commit()


def _write_steps(conn, sequence_id: int, steps: list[dict]) -> None:
    conn.execute("DELETE FROM sequence_steps WHERE sequence_id = ?", (sequence_id,))
    for i, s in enumerate(steps):
        conn.execute(
            "INSERT INTO sequence_steps (sequence_id, position, step_type, wait_days, subject, body) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (sequence_id, i, s["step_type"], int(s.get("wait_days") or 0), s.get("subject") or "", s.get("body") or ""),
        )


def _steps(conn, sequence_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, position, step_type, wait_days, subject, body FROM sequence_steps "
        "WHERE sequence_id = ? ORDER BY position", (sequence_id,))]


def list_sequences(conn) -> list[dict]:
    seed_sequences(conn)
    out = []
    for r in conn.execute("SELECT * FROM outreach_sequences ORDER BY id"):
        d = dict(r)
        d["auto_send"] = bool(d["auto_send"])
        d["steps"] = _steps(conn, d["id"])
        counts = {row[0]: row[1] for row in conn.execute(
            "SELECT status, COUNT(*) FROM sequence_enrollments WHERE sequence_id = ? GROUP BY status", (d["id"],))}
        d["enrollment_counts"] = counts
        d["active"] = counts.get("active", 0) + counts.get("awaiting_review", 0)
        out.append(d)
    return out


def get_sequence(conn, sequence_id: int) -> dict | None:
    seed_sequences(conn)
    r = conn.execute("SELECT * FROM outreach_sequences WHERE id = ?", (sequence_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["auto_send"] = bool(d["auto_send"])
    d["steps"] = _steps(conn, sequence_id)
    return d


def validate_steps(steps) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    clean: list[dict] = []
    if not isinstance(steps, list) or not steps:
        return [], ["A sequence needs at least one step"]
    if len(steps) > 30:
        errors.append("At most 30 steps")
    for i, s in enumerate(steps[:30], 1):
        if not isinstance(s, dict) or s.get("step_type") not in STEP_TYPES:
            errors.append(f"Step {i}: unknown type")
            continue
        t = s["step_type"]
        if t == "email":
            subj, body = str(s.get("subject") or "").strip(), str(s.get("body") or "").strip()
            if not subj or not body:
                errors.append(f"Step {i}: subject and body are required")
            if len(subj) > 300 or len(body) > 10000:
                errors.append(f"Step {i}: too long")
            clean.append({"step_type": t, "subject": subj, "body": body})
        elif t == "wait":
            try:
                days = int(s.get("wait_days"))
                if not 1 <= days <= 60:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append(f"Step {i}: wait must be 1-60 business days")
                days = 1
            clean.append({"step_type": t, "wait_days": days})
        else:
            clean.append({"step_type": t})
    if not any(c["step_type"] == "email" for c in clean):
        errors.append("A sequence needs at least one email step")
    return clean, errors


def update_sequence(conn, sequence_id: int, data: dict) -> dict:
    seq = get_sequence(conn, sequence_id)
    if not seq:
        return {"status": "error", "code": "not_found", "message": "Sequence not found"}
    name = str(data.get("name", seq["name"]) or "").strip()
    if not name or len(name) > 120:
        return {"status": "error", "message": "Name is required (max 120 characters)"}
    auto_send = bool(data.get("auto_send", seq["auto_send"]))
    if "steps" in data:
        steps, errors = validate_steps(data["steps"])
        if errors:
            return {"status": "error", "message": "; ".join(errors)}
        _write_steps(conn, sequence_id, steps)
    conn.execute(
        "UPDATE outreach_sequences SET name = ?, description = ?, auto_send = ?, updated_at = datetime('now') WHERE id = ?",
        (name, str(data.get("description", seq["description"]) or "")[:500], int(auto_send), sequence_id),
    )
    conn.commit()
    return {"status": "ok", "sequence": get_sequence(conn, sequence_id)}


# ─── Contacts / preview ─────────────────────────────────────────────────────

def list_contacts(conn, limit: int = 300) -> list[dict]:
    """Leads and past outreach recipients the user can enrol or preview against."""
    seen: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT id, recipient_name, recipient_email, company, role, stage FROM pipeline_leads "
        "WHERE recipient_email IS NOT NULL AND recipient_email LIKE '%@%' ORDER BY updated_at DESC LIMIT ?", (limit,)):
        em = r["recipient_email"].strip().lower()
        seen.setdefault(em, {"key": f"lead:{r['id']}", "lead_id": r["id"], "email": em,
                             "name": r["recipient_name"] or "", "company": r["company"] or "",
                             "role": r["role"] or "", "source": "lead", "stage": r["stage"]})
    for r in conn.execute(
        "SELECT MAX(id) AS id, recipient_email, MAX(company) AS company, MAX(role) AS role FROM email_outreach "
        "WHERE recipient_email LIKE '%@%' GROUP BY LOWER(recipient_email) ORDER BY MAX(id) DESC LIMIT ?", (limit,)):
        em = r["recipient_email"].strip().lower()
        seen.setdefault(em, {"key": f"outreach:{r['id']}", "lead_id": None, "email": em, "name": "",
                             "company": r["company"] or "", "role": r["role"] or "", "source": "outreach", "stage": None})
    return list(seen.values())[:limit]


def preview_step(step: dict, contact: dict) -> dict:
    ctx = {"first_name": first_name_of(contact.get("name", "")), "company": contact.get("company", ""),
           "role": contact.get("role", "")}
    subj, m1 = render(step.get("subject", ""), ctx)
    body, m2 = render(step.get("body", ""), ctx)
    return {"subject": subj, "body": body, "missing": sorted(set(m1 + m2))}


def improve_step(subject: str, body: str, instruction: str = "", llm=None) -> dict:
    """Rewrite one step with the cloud LLM used for email drafting. Keeps placeholders."""
    if not (subject or body):
        return {"status": "error", "message": "Write a subject or body first"}
    if llm is None:
        from llm.client import call_cloud_llm as llm
    prompt = (
        "You improve a single step of a job-search outreach email sequence. Make it shorter, specific and "
        "polite; no flattery, no exclamation marks, under 120 words. Keep these placeholders exactly as "
        "written wherever they appear: {first_name}, {company}, {role}. Do not invent facts, names, "
        "metrics or employers.\n"
        + (f"Extra instruction from the user: {instruction[:300]}\n" if instruction else "")
        + "Reply in exactly this format:\nSubject: <subject>\n\n<body>\n\n"
        f"Current subject: {subject}\nCurrent body:\n{body}"
    )
    try:
        text = llm(prompt, max_tokens=600, temperature=0.4)
    except Exception as e:  # provider down / no key
        return {"status": "error", "code": "llm_unavailable", "message": f"AI is unavailable: {e}"[:300]}
    if not text or not text.strip():
        return {"status": "error", "code": "llm_unavailable", "message": "AI returned an empty draft"}
    text = text.strip().strip("`").strip()
    new_subject, new_body = subject, text
    m = re.match(r"\s*Subject:\s*(.+?)\n(.*)", text, re.S)
    if m:
        new_subject, new_body = m.group(1).strip().strip('"'), m.group(2).strip()
    return {"status": "ok", "subject": new_subject, "body": new_body}


# ─── Enrollment ─────────────────────────────────────────────────────────────

def enroll(conn, sequence_id: int, contacts: list[dict], now_utc: datetime | None = None) -> dict:
    """Enrol contacts. Each: {email, name?, company?, role?, lead_id?}. Starts immediately (next tick)."""
    if not get_sequence(conn, sequence_id):
        return {"status": "error", "code": "not_found", "message": "Sequence not found"}
    now = _ts(now_utc or _utcnow())
    g = get_guardrails()
    added, skipped = 0, []
    for c in contacts[:500]:
        em = str(c.get("email") or "").strip().lower()
        if "@" not in em:
            skipped.append({"email": em, "reason": "Not a valid email address"})
            continue
        own = g.get("employer_domain") or ""
        if own and (_domain(em) == own or _domain(em).endswith("." + own)):
            skipped.append({"email": em, "reason": "Your own employer's domain"})
            continue
        sup = is_suppressed(conn, em)
        if sup:
            skipped.append({"email": em, "reason": f"Suppressed ({sup})"})
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO sequence_enrollments (sequence_id, recipient_email, recipient_name, company, role, "
            "lead_id, status, current_step, next_run_at, created_at) VALUES (?, ?, ?, ?, ?, ?, 'active', 0, ?, ?)",
            (sequence_id, em, str(c.get("name") or "")[:200], str(c.get("company") or "")[:200],
             str(c.get("role") or "")[:200], c.get("lead_id"), now, now),
        )
        if cur.rowcount:
            added += 1
        else:
            skipped.append({"email": em, "reason": "Already in this sequence"})
    conn.commit()
    return {"status": "ok", "enrolled": added, "skipped": skipped,
            "message": f"Enrolled {added}" + (f", skipped {len(skipped)}" if skipped else "")}


def list_enrollments(conn, sequence_id: int | None = None) -> list[dict]:
    ensure_tables(conn)
    q = ("SELECT e.*, s.name AS sequence_name FROM sequence_enrollments e "
         "JOIN outreach_sequences s ON s.id = e.sequence_id")
    args: tuple = ()
    if sequence_id:
        q += " WHERE e.sequence_id = ?"
        args = (sequence_id,)
    return [dict(r) for r in conn.execute(q + " ORDER BY e.updated_at DESC LIMIT 500", args)]


def _stop(conn, enrollment_id: int, reason: str) -> None:
    conn.execute(
        "UPDATE sequence_enrollments SET status = ?, stop_reason = ?, next_run_at = NULL, updated_at = datetime('now') "
        "WHERE id = ?", ("completed" if reason == "completed" else "stopped", reason, enrollment_id))
    if reason != "completed":
        conn.execute("UPDATE sequence_queue SET status = 'skipped', reason = ? WHERE enrollment_id = ? "
                     "AND status IN ('pending_review', 'approved')", (reason, enrollment_id))


def stop_enrollment(conn, enrollment_id: int) -> dict:
    ensure_tables(conn)
    if not conn.execute("SELECT 1 FROM sequence_enrollments WHERE id = ?", (enrollment_id,)).fetchone():
        return {"status": "error", "code": "not_found", "message": "Enrollment not found"}
    _stop(conn, enrollment_id, "manual")
    conn.commit()
    return {"status": "ok"}


def has_replied(conn, email: str, since: str | None) -> bool:
    email = (email or "").lower()
    row = conn.execute(
        "SELECT 1 FROM email_outreach WHERE LOWER(recipient_email) = ? AND "
        "(status = 'replied' OR reply_detected_at IS NOT NULL) AND (? IS NULL OR COALESCE(reply_detected_at, sent_at, created_at) >= ?) LIMIT 1",
        (email, since, since),
    ).fetchone()
    if row:
        return True
    row = conn.execute(
        "SELECT 1 FROM pipeline_leads WHERE LOWER(recipient_email) = ? AND stage IN ('replied','interviewing','offer') "
        "AND (? IS NULL OR updated_at >= ?) LIMIT 1", (email, since, since)).fetchone()
    return bool(row)


# ─── Sending + scheduler ────────────────────────────────────────────────────

def _default_send(to_email: str, subject: str, body: str) -> dict:
    from services.email_service import send_email
    return send_email(to_email, subject, body)


def _record_send(conn, enrollment: dict, subject: str, body: str, now_utc: datetime, result: dict) -> int:
    sent = result.get("status") == "sent"
    oid = conn.execute(
        "INSERT INTO email_outreach (recipient_email, subject, body, status, sent_at, source, outreach_type, company, role, "
        "error_message, error_type) VALUES (?, ?, ?, ?, ?, 'sequence', 'sequence', ?, ?, ?, ?)",
        (enrollment["recipient_email"], subject, body, "sent" if sent else "failed",
         _ts(now_utc) if sent else None, enrollment.get("company") or None, enrollment.get("role") or None,
         None if sent else str(result.get("error_message") or "Send failed")[:500],
         None if sent else result.get("error_type", "unknown")),
    ).lastrowid
    if sent:
        if enrollment.get("first_outreach_id"):
            # Later steps count as follow-ups on the first email (followup_cadence bookkeeping).
            from services.followup_cadence import record_followup
            record_followup(conn, enrollment["first_outreach_id"])
        else:
            conn.execute("UPDATE sequence_enrollments SET first_outreach_id = ? WHERE id = ?", (oid, enrollment["id"]))
            enrollment["first_outreach_id"] = oid
    return oid


def _send_queue_item(conn, item: dict, enrollment: dict, now_utc: datetime, send_fn, guardrails: dict) -> dict:
    """Gate + send one queued email. Returns {sent, code, reason}."""
    gate = check_guardrails(conn, item["recipient_email"], now_utc, guardrails)
    if not gate["ok"]:
        if gate["retryable"]:
            conn.execute("UPDATE sequence_queue SET reason = ? WHERE id = ?", (gate["reason"], item["id"]))
        else:
            conn.execute("UPDATE sequence_queue SET status = 'blocked', reason = ? WHERE id = ?", (gate["reason"], item["id"]))
            _stop(conn, enrollment["id"], gate["code"])
        return {"sent": False, **gate}
    try:
        result = send_fn(item["recipient_email"], item["subject"], item["body"])
    except Exception as e:
        result = {"status": "failed", "error_message": str(e), "error_type": "unknown"}
    oid = _record_send(conn, enrollment, item["subject"], item["body"], now_utc, result)
    if result.get("status") == "sent":
        conn.execute("UPDATE sequence_queue SET status = 'sent', sent_at = ?, outreach_id = ?, reason = NULL WHERE id = ?",
                     (_ts(now_utc), oid, item["id"]))
        conn.execute("UPDATE sequence_enrollments SET status = 'active', current_step = current_step + 1, "
                     "next_run_at = ?, updated_at = datetime('now') WHERE id = ?", (_ts(now_utc), enrollment["id"]))
        return {"sent": True, "code": "ok", "reason": ""}
    conn.execute("UPDATE sequence_queue SET status = 'failed', reason = ?, outreach_id = ? WHERE id = ?",
                 (str(result.get("error_message") or "Send failed")[:300], oid, item["id"]))
    return {"sent": False, "code": "send_failed", "reason": result.get("error_message") or "Send failed"}


def run_scheduler(conn, now_utc: datetime | None = None, send_fn=None, guardrails: dict | None = None) -> dict:
    """Advance every due enrollment for the current user. Idempotent; safe to call often."""
    seed_sequences(conn)
    now = now_utc or _utcnow()
    send_fn = send_fn or _default_send
    g = guardrails or get_guardrails()
    stats = {"drafted": 0, "sent": 0, "deferred": 0, "stopped": 0, "completed": 0, "waiting": 0}

    # 1) Approved items waiting on a retryable guardrail.
    for item in [dict(r) for r in conn.execute("SELECT * FROM sequence_queue WHERE status = 'approved' ORDER BY id")]:
        e = dict(conn.execute("SELECT * FROM sequence_enrollments WHERE id = ?", (item["enrollment_id"],)).fetchone())
        if has_replied(conn, e["recipient_email"], e["created_at"]):
            _stop(conn, e["id"], "replied"); stats["stopped"] += 1; continue
        r = _send_queue_item(conn, item, e, now, send_fn, g)
        stats["sent" if r["sent"] else "deferred"] += 1

    # 2) Due active enrollments.
    due = [dict(r) for r in conn.execute(
        "SELECT * FROM sequence_enrollments WHERE status = 'active' AND next_run_at IS NOT NULL AND next_run_at <= ? "
        "ORDER BY next_run_at", (_ts(now),))]
    for e in due:
        seq = get_sequence(conn, e["sequence_id"])
        steps = seq["steps"] if seq else []
        # Global rule: any reply or bounce stops the sequence.
        if has_replied(conn, e["recipient_email"], e["created_at"]):
            _stop(conn, e["id"], "replied"); stats["stopped"] += 1; continue
        if is_suppressed(conn, e["recipient_email"]):
            _stop(conn, e["id"], "suppressed"); stats["stopped"] += 1; continue
        pos = e["current_step"]
        while True:
            if pos >= len(steps):
                _stop(conn, e["id"], "completed"); stats["completed"] += 1
                break
            step = steps[pos]
            if step["step_type"] == "wait":
                nxt = add_business_days(now, step["wait_days"])
                conn.execute("UPDATE sequence_enrollments SET current_step = ?, next_run_at = ?, updated_at = datetime('now') "
                             "WHERE id = ?", (pos + 1, _ts(nxt), e["id"]))
                stats["waiting"] += 1
                break
            if step["step_type"] == "stop_if_replied":
                pos += 1  # reply already checked above
                continue
            # email
            pv = preview_step(step, {"name": e["recipient_name"], "company": e["company"], "role": e["role"]})
            qid = conn.execute(
                "INSERT INTO sequence_queue (enrollment_id, step_id, recipient_email, subject, body, status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (e["id"], step["id"], e["recipient_email"], pv["subject"], pv["body"],
                 "approved" if seq["auto_send"] else "pending_review")).lastrowid
            conn.execute("UPDATE sequence_enrollments SET current_step = ?, status = 'awaiting_review', next_run_at = NULL, "
                         "updated_at = datetime('now') WHERE id = ?", (pos, e["id"]))
            stats["drafted"] += 1
            if seq["auto_send"]:
                item = dict(conn.execute("SELECT * FROM sequence_queue WHERE id = ?", (qid,)).fetchone())
                e_now = dict(conn.execute("SELECT * FROM sequence_enrollments WHERE id = ?", (e["id"],)).fetchone())
                r = _send_queue_item(conn, item, e_now, now, send_fn, g)
                stats["sent" if r["sent"] else "deferred"] += 1
            break
    conn.commit()
    return {"status": "ok", **stats}


def list_queue(conn, status: str = "pending_review") -> list[dict]:
    ensure_tables(conn)
    statuses = QUEUE_OPEN if status == "open" else (status,)
    marks = ",".join("?" * len(statuses))
    return [dict(r) for r in conn.execute(
        f"SELECT q.*, e.sequence_id, e.recipient_name, e.company, e.role, s.name AS sequence_name "
        f"FROM sequence_queue q JOIN sequence_enrollments e ON e.id = q.enrollment_id "
        f"JOIN outreach_sequences s ON s.id = e.sequence_id WHERE q.status IN ({marks}) ORDER BY q.id DESC LIMIT 300",
        statuses)]


def approve_queue_item(conn, item_id: int, subject: str | None = None, body: str | None = None,
                       now_utc: datetime | None = None, send_fn=None, guardrails: dict | None = None) -> dict:
    """User approved a draft: apply edits, then send now if guardrails allow, else keep it approved for later."""
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM sequence_queue WHERE id = ?", (item_id,)).fetchone()
    if not row:
        return {"status": "error", "code": "not_found", "message": "Draft not found"}
    item = dict(row)
    if item["status"] not in QUEUE_OPEN:
        return {"status": "error", "message": f"Draft is already {item['status']}"}
    if subject is not None:
        item["subject"] = subject.strip()[:300]
    if body is not None:
        item["body"] = body.strip()[:10000]
    if not item["subject"] or not item["body"]:
        return {"status": "error", "message": "Subject and body are required"}
    conn.execute("UPDATE sequence_queue SET subject = ?, body = ?, status = 'approved' WHERE id = ?",
                 (item["subject"], item["body"], item_id))
    e = dict(conn.execute("SELECT * FROM sequence_enrollments WHERE id = ?", (item["enrollment_id"],)).fetchone())
    if has_replied(conn, e["recipient_email"], e["created_at"]):
        _stop(conn, e["id"], "replied")
        conn.commit()
        return {"status": "ok", "sent": False, "code": "replied", "message": "They already replied, so the sequence stopped"}
    r = _send_queue_item(conn, item, e, now_utc or _utcnow(), send_fn or _default_send, guardrails or get_guardrails())
    conn.commit()
    if r["sent"]:
        return {"status": "ok", "sent": True, "message": f"Sent to {item['recipient_email']}"}
    if r.get("retryable"):
        return {"status": "ok", "sent": False, "code": r["code"], "message": f"Approved. Will send later: {r['reason']}"}
    return {"status": "error", "sent": False, "code": r["code"], "message": r["reason"]}


def skip_queue_item(conn, item_id: int) -> dict:
    ensure_tables(conn)
    row = conn.execute("SELECT * FROM sequence_queue WHERE id = ?", (item_id,)).fetchone()
    if not row or row["status"] not in QUEUE_OPEN:
        return {"status": "error", "code": "not_found", "message": "Draft not found"}
    conn.execute("UPDATE sequence_queue SET status = 'skipped', reason = 'Skipped by you' WHERE id = ?", (item_id,))
    # Skipping a step moves the enrollment on to the next step.
    conn.execute("UPDATE sequence_enrollments SET status = 'active', current_step = current_step + 1, next_run_at = ?, "
                 "updated_at = datetime('now') WHERE id = ? AND status = 'awaiting_review'", (_ts(_utcnow()), row["enrollment_id"]))
    conn.commit()
    return {"status": "ok"}


# ─── KPIs ───────────────────────────────────────────────────────────────────

POSITIVE_REPLY_TYPES = ("interested", "interview", "offer")


def outreach_kpis(conn, days: int = 30, now_utc: datetime | None = None) -> dict:
    since = _ts((now_utc or _utcnow()) - timedelta(days=days))
    row = conn.execute(
        "SELECT "
        " SUM(CASE WHEN status IN ('sent','replied','bounced') OR (status = 'failed' AND error_type = 'bounced') THEN 1 ELSE 0 END),"
        " SUM(CASE WHEN status = 'replied' OR reply_detected_at IS NOT NULL THEN 1 ELSE 0 END),"
        " SUM(CASE WHEN reply_type IN ('interested','interview','offer') THEN 1 ELSE 0 END),"
        " SUM(CASE WHEN status = 'bounced' OR error_type = 'bounced' THEN 1 ELSE 0 END) "
        "FROM email_outreach WHERE COALESCE(sent_at, created_at) >= ?", (since,)).fetchone()
    sent, replied, positive, bounced = (int(x or 0) for x in row)
    return {
        "days": days, "sent": sent, "replied": replied, "positive_replies": positive, "bounces": bounced,
        "reply_rate": round(replied / sent, 4) if sent else None,
    }
