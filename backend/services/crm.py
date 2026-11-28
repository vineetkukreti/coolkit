"""Job-search CRM: contacts, tasks, interviews and the activity timeline.

pipeline_leads is the hub. Every mutating function here writes one row to
`activities` so the application record and contact drawer show a full history.
All functions take a per-user connection (from db.init_db()) and never open a
database themselves.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

RELATIONSHIPS = ("recruiter", "hiring_manager", "referral", "peer")
INTERVIEW_TYPES = ("phone", "video", "onsite", "technical", "take_home", "other")
INTERVIEW_STATUSES = ("scheduled", "completed", "cancelled")

# CRM stepper stages and how each maps onto the legacy pipeline_leads.stage CHECK.
CRM_STAGES = ("saved", "applied", "screening", "interview", "offer", "closed")
CRM_TO_LEGACY = {
    "saved": "applied", "applied": "applied", "screening": "replied",
    "interview": "interviewing", "offer": "offer", "closed": "rejected",
}
LEGACY_TO_CRM = {
    "applied": "applied", "replied": "screening", "interviewing": "interview",
    "offer": "offer", "rejected": "closed",
}

FOLLOW_UP_DAYS = 7
_SYNTHETIC_EMAIL = re.compile(r"^application@", re.I)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _clean(v):
    if v is None:
        return None
    v = str(v).strip()
    return v or None


# ─── Activity ────────────────────────────────────────────────────────────────

def log_activity(conn, *, entity_type: str, entity_id: int | None, type: str, title: str,
                 detail: str | None = None, lead_id: int | None = None, contact_id: int | None = None) -> int:
    cur = conn.execute(
        """INSERT INTO activities (lead_id, contact_id, entity_type, entity_id, type, title, detail, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (lead_id, contact_id, entity_type, entity_id, type, title, detail, _now()),
    )
    return cur.lastrowid


def list_activities(conn, *, lead_id: int | None = None, contact_id: int | None = None, limit: int = 200) -> list[dict]:
    where, args = [], []
    if lead_id is not None:
        where.append("lead_id = ?"); args.append(lead_id)
    if contact_id is not None:
        where.append("contact_id = ?"); args.append(contact_id)
    sql = "SELECT * FROM activities"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    return [dict(r) for r in conn.execute(sql, (*args, limit)).fetchall()]


def _lead_exists(conn, lead_id) -> bool:
    return conn.execute("SELECT 1 FROM pipeline_leads WHERE id = ?", (lead_id,)).fetchone() is not None


def _require_lead(conn, lead_id):
    if lead_id is not None and not _lead_exists(conn, lead_id):
        raise NotFound("Application not found")


# ─── Contacts ────────────────────────────────────────────────────────────────

_CONTACT_FIELDS = ("name", "title", "company", "email", "linkedin", "relationship", "notes", "last_contacted")


def _validate_contact(data: dict, partial: bool = False) -> dict:
    out = {k: _clean(data.get(k)) for k in _CONTACT_FIELDS if k in data}
    if not partial or "name" in out:
        if not out.get("name"):
            raise Invalid("Name is required")
    if out.get("email"):
        out["email"] = out["email"].lower()
        if not _EMAIL_RE.match(out["email"]):
            raise Invalid("Email address looks invalid")
    if "relationship" in out:
        out["relationship"] = out["relationship"] or "recruiter"
        if out["relationship"] not in RELATIONSHIPS:
            raise Invalid(f"Relationship must be one of: {', '.join(RELATIONSHIPS)}")
    return out


def _email_taken(conn, email, exclude_id=None) -> bool:
    if not email:
        return False
    row = conn.execute("SELECT id FROM contacts WHERE lower(email) = lower(?)", (email,)).fetchone()
    return bool(row) and row["id"] != exclude_id


def _contact_row(conn, contact_id: int) -> dict:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if not row:
        raise NotFound("Contact not found")
    return dict(row)


def _decorate_contact(conn, c: dict) -> dict:
    c["leads"] = [dict(r) for r in conn.execute(
        """SELECT pl.id, pl.company, pl.role, pl.stage, pl.crm_stage
           FROM lead_contacts lc JOIN pipeline_leads pl ON pl.id = lc.lead_id
           WHERE lc.contact_id = ? ORDER BY pl.updated_at DESC""", (c["id"],)).fetchall()]
    for l in c["leads"]:
        l["crm_stage"] = l.get("crm_stage") or LEGACY_TO_CRM.get(l.get("stage"), "applied")
    nxt = conn.execute(
        """SELECT id, title, due FROM tasks WHERE done = 0 AND (contact_id = ? OR lead_id IN
               (SELECT lead_id FROM lead_contacts WHERE contact_id = ?))
           ORDER BY due IS NULL, due ASC, id ASC LIMIT 1""", (c["id"], c["id"])).fetchone()
    c["next_task"] = dict(nxt) if nxt else None
    c["needs_follow_up"] = _needs_follow_up(c)
    return c


def _needs_follow_up(c: dict) -> bool:
    """No upcoming step and either never contacted or silent for FOLLOW_UP_DAYS."""
    if c.get("next_task"):
        due = c["next_task"].get("due")
        return bool(due and due[:10] <= datetime.now().strftime("%Y-%m-%d"))
    last = c.get("last_contacted")
    if not last:
        return bool(c.get("leads"))
    try:
        ts = datetime.fromisoformat(last.replace("Z", "")[:19])
    except ValueError:
        return False
    return datetime.now() - ts > timedelta(days=FOLLOW_UP_DAYS)


SEGMENTS = ("all", "recruiters", "hiring_managers", "referrals", "follow_up")
_SEGMENT_REL = {"recruiters": "recruiter", "hiring_managers": "hiring_manager", "referrals": "referral"}


def list_contacts(conn, *, q: str = "", segment: str = "all") -> dict:
    sql, args = "SELECT * FROM contacts", []
    where = []
    if segment in _SEGMENT_REL:
        where.append("relationship = ?"); args.append(_SEGMENT_REL[segment])
    if q:
        like = f"%{q.strip().lower()}%"
        where.append("(lower(name) LIKE ? OR lower(coalesce(company,'')) LIKE ? OR lower(coalesce(email,'')) LIKE ? OR lower(coalesce(title,'')) LIKE ?)")
        args += [like] * 4
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY coalesce(last_contacted, created_at) DESC, id DESC"
    contacts = [_decorate_contact(conn, dict(r)) for r in conn.execute(sql, args).fetchall()]
    if segment == "follow_up":
        contacts = [c for c in contacts if c["needs_follow_up"]]
    counts = {s: 0 for s in SEGMENTS}
    for r in conn.execute("SELECT relationship, COUNT(*) n FROM contacts GROUP BY relationship").fetchall():
        for seg, rel in _SEGMENT_REL.items():
            if r["relationship"] == rel:
                counts[seg] = r["n"]
    counts["all"] = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    counts["follow_up"] = sum(
        1 for r in conn.execute("SELECT * FROM contacts").fetchall() if _decorate_contact(conn, dict(r))["needs_follow_up"]
    )
    return {"contacts": contacts, "total": len(contacts), "counts": counts}


def get_contact(conn, contact_id: int) -> dict:
    c = _decorate_contact(conn, _contact_row(conn, contact_id))
    c["activities"] = list_activities(conn, contact_id=contact_id, limit=100)
    c["tasks"] = [dict(r) for r in conn.execute(
        "SELECT * FROM tasks WHERE contact_id = ? ORDER BY done, due IS NULL, due", (contact_id,)).fetchall()]
    return c


def create_contact(conn, data: dict) -> dict:
    fields = _validate_contact(data)
    fields.setdefault("relationship", "recruiter")
    if _email_taken(conn, fields.get("email")):
        raise Invalid("A contact with this email already exists")
    cols = list(fields)
    cur = conn.execute(
        f"INSERT INTO contacts ({', '.join(cols)}, source, created_at, updated_at) VALUES ({', '.join('?' * len(cols))}, ?, ?, ?)",
        (*fields.values(), _clean(data.get("source")) or "manual", _now(), _now()),
    )
    cid = cur.lastrowid
    log_activity(conn, entity_type="contact", entity_id=cid, contact_id=cid, type="contact_created",
                 title=f"Contact added: {fields['name']}")
    lead_id = data.get("lead_id")
    if lead_id:
        link_contact(conn, int(lead_id), cid, commit=False)
    conn.commit()
    return get_contact(conn, cid)


def update_contact(conn, contact_id: int, data: dict) -> dict:
    before = _contact_row(conn, contact_id)
    fields = _validate_contact(data, partial=True)
    if _email_taken(conn, fields.get("email"), exclude_id=contact_id):
        raise Invalid("A contact with this email already exists")
    changed = [k for k, v in fields.items() if before.get(k) != v]
    if changed:
        sets = ", ".join(f"{k} = ?" for k in changed)
        conn.execute(f"UPDATE contacts SET {sets}, updated_at = ? WHERE id = ?",
                     (*[fields[k] for k in changed], _now(), contact_id))
        log_activity(conn, entity_type="contact", entity_id=contact_id, contact_id=contact_id, type="contact_updated",
                     title="Contact updated", detail="Changed: " + ", ".join(changed))
        conn.commit()
    return get_contact(conn, contact_id)


def delete_contact(conn, contact_id: int) -> None:
    c = _contact_row(conn, contact_id)
    log_activity(conn, entity_type="contact", entity_id=contact_id, type="contact_deleted",
                 title=f"Contact removed: {c['name']}")
    conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    conn.commit()


def link_contact(conn, lead_id: int, contact_id: int, commit: bool = True) -> None:
    _require_lead(conn, lead_id)
    c = _contact_row(conn, contact_id)
    cur = conn.execute("INSERT OR IGNORE INTO lead_contacts (lead_id, contact_id) VALUES (?, ?)", (lead_id, contact_id))
    if cur.rowcount:
        log_activity(conn, entity_type="contact", entity_id=contact_id, lead_id=lead_id, contact_id=contact_id,
                     type="contact_linked", title=f"{c['name']} linked to application")
    if commit:
        conn.commit()


def unlink_contact(conn, lead_id: int, contact_id: int) -> None:
    c = _contact_row(conn, contact_id)
    cur = conn.execute("DELETE FROM lead_contacts WHERE lead_id = ? AND contact_id = ?", (lead_id, contact_id))
    if cur.rowcount:
        log_activity(conn, entity_type="contact", entity_id=contact_id, lead_id=lead_id, contact_id=contact_id,
                     type="contact_unlinked", title=f"{c['name']} unlinked from application")
    conn.commit()


INTERACTION_TYPES = ("email", "call", "meeting", "message", "other")


def log_interaction(conn, contact_id: int, data: dict) -> dict:
    c = _contact_row(conn, contact_id)
    kind = _clean(data.get("kind")) or "other"
    if kind not in INTERACTION_TYPES:
        raise Invalid(f"Interaction must be one of: {', '.join(INTERACTION_TYPES)}")
    at = _clean(data.get("at")) or _now()
    lead_id = data.get("lead_id")
    _require_lead(conn, lead_id)
    conn.execute("UPDATE contacts SET last_contacted = ?, updated_at = ? WHERE id = ?", (at, _now(), contact_id))
    log_activity(conn, entity_type="contact", entity_id=contact_id, contact_id=contact_id, lead_id=lead_id,
                 type=f"interaction_{kind}", title=f"Logged {kind} with {c['name']}", detail=_clean(data.get("notes")))
    conn.commit()
    return get_contact(conn, contact_id)


def import_contacts(conn) -> dict:
    """Create contacts from email_outreach + pipeline_leads, deduplicated by email.

    Existing contacts are never overwritten (blank fields are filled in). Synthetic
    `application@domain` addresses from portal applications are skipped.
    """
    from routes.pipeline import _name_from_email  # reuse the existing heuristic

    people: dict[str, dict] = {}

    def add(email, name=None, company=None, last=None, lead_id=None, source="import"):
        email = (email or "").strip().lower()
        if not email or not _EMAIL_RE.match(email) or _SYNTHETIC_EMAIL.match(email):
            return
        p = people.setdefault(email, {"email": email, "name": None, "company": None, "last": None,
                                      "leads": set(), "source": source})
        p["name"] = p["name"] or _clean(name)
        p["company"] = p["company"] or _clean(company)
        if last and (not p["last"] or last > p["last"]):
            p["last"] = last
        if lead_id:
            p["leads"].add(lead_id)

    for r in conn.execute(
        """SELECT recipient_email, company, sent_at FROM email_outreach
           WHERE status IN ('sent', 'replied', 'draft', 'pending')""").fetchall():
        add(r["recipient_email"], company=r["company"], last=r["sent_at"], source="email_outreach")
    for r in conn.execute("SELECT id, recipient_email, recipient_name, company FROM pipeline_leads").fetchall():
        add(r["recipient_email"], name=r["recipient_name"], company=r["company"], lead_id=r["id"], source="pipeline")

    created = linked = skipped = 0
    for email, p in people.items():
        row = conn.execute("SELECT * FROM contacts WHERE lower(email) = ?", (email,)).fetchone()
        if row:
            cid = row["id"]
            skipped += 1
            fills = {}
            if not row["company"] and p["company"]:
                fills["company"] = p["company"]
            if p["last"] and (not row["last_contacted"] or p["last"] > row["last_contacted"]):
                fills["last_contacted"] = p["last"]
            if fills:
                conn.execute(f"UPDATE contacts SET {', '.join(f'{k} = ?' for k in fills)} WHERE id = ?",
                             (*fills.values(), cid))
        else:
            name = p["name"] or _name_from_email(email) or email
            cur = conn.execute(
                """INSERT INTO contacts (name, company, email, relationship, last_contacted, source, created_at, updated_at)
                   VALUES (?, ?, ?, 'recruiter', ?, ?, ?, ?)""",
                (name, p["company"], email, p["last"], p["source"], _now(), _now()))
            cid = cur.lastrowid
            created += 1
            log_activity(conn, entity_type="contact", entity_id=cid, contact_id=cid, type="contact_imported",
                         title=f"Imported {name} from {p['source'].replace('_', ' ')}")
        for lead_id in p["leads"]:
            cur = conn.execute("INSERT OR IGNORE INTO lead_contacts (lead_id, contact_id) VALUES (?, ?)", (lead_id, cid))
            if cur.rowcount:
                linked += 1
                log_activity(conn, entity_type="contact", entity_id=cid, contact_id=cid, lead_id=lead_id,
                             type="contact_linked", title="Contact linked to application (import)")
    conn.commit()
    return {"created": created, "existing": skipped, "linked": linked}


# ─── Tasks ───────────────────────────────────────────────────────────────────

def _task_row(conn, task_id: int) -> dict:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        raise NotFound("Task not found")
    return dict(row)


def list_tasks(conn, *, lead_id: int | None = None, contact_id: int | None = None,
               include_done: bool = True) -> list[dict]:
    where, args = [], []
    if lead_id is not None:
        where.append("t.lead_id = ?"); args.append(lead_id)
    if contact_id is not None:
        where.append("t.contact_id = ?"); args.append(contact_id)
    if not include_done:
        where.append("t.done = 0")
    sql = """SELECT t.*, pl.company AS lead_company, pl.role AS lead_role
             FROM tasks t LEFT JOIN pipeline_leads pl ON pl.id = t.lead_id"""
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY t.done, t.due IS NULL, t.due, t.id"
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def create_task(conn, data: dict) -> dict:
    title = _clean(data.get("title"))
    if not title:
        raise Invalid("Title is required")
    lead_id = data.get("lead_id") or None
    contact_id = data.get("contact_id") or None
    _require_lead(conn, lead_id)
    if contact_id:
        _contact_row(conn, contact_id)
    cur = conn.execute(
        "INSERT INTO tasks (lead_id, contact_id, title, due, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (lead_id, contact_id, title, _clean(data.get("due")), _now(), _now()))
    tid = cur.lastrowid
    log_activity(conn, entity_type="task", entity_id=tid, lead_id=lead_id, contact_id=contact_id,
                 type="task_created", title=f"Task added: {title}", detail=_clean(data.get("due")))
    conn.commit()
    return _task_row(conn, tid)


def update_task(conn, task_id: int, data: dict) -> dict:
    t = _task_row(conn, task_id)
    sets, args, kind = [], [], "task_updated"
    if "title" in data:
        title = _clean(data["title"])
        if not title:
            raise Invalid("Title is required")
        sets.append("title = ?"); args.append(title)
    if "due" in data:
        sets.append("due = ?"); args.append(_clean(data["due"]))
    if "done" in data:
        done = 1 if data["done"] else 0
        sets += ["done = ?", "done_at = ?"]; args += [done, _now() if done else None]
        if done != t["done"]:
            kind = "task_completed" if done else "task_reopened"
    if not sets:
        return t
    conn.execute(f"UPDATE tasks SET {', '.join(sets)}, updated_at = ? WHERE id = ?", (*args, _now(), task_id))
    label = {"task_completed": "Task completed", "task_reopened": "Task reopened"}.get(kind, "Task updated")
    log_activity(conn, entity_type="task", entity_id=task_id, lead_id=t["lead_id"], contact_id=t["contact_id"],
                 type=kind, title=f"{label}: {data.get('title') or t['title']}")
    conn.commit()
    return _task_row(conn, task_id)


def delete_task(conn, task_id: int) -> None:
    t = _task_row(conn, task_id)
    log_activity(conn, entity_type="task", entity_id=task_id, lead_id=t["lead_id"], contact_id=t["contact_id"],
                 type="task_deleted", title=f"Task removed: {t['title']}")
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()


# ─── Interviews ──────────────────────────────────────────────────────────────

def _parse_dt(v: str, field: str) -> str:
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M")
    except (ValueError, AttributeError):
        raise Invalid(f"{field} must be an ISO date-time")


def _interview_row(conn, iid: int) -> dict:
    row = conn.execute(
        """SELECT i.*, pl.company, pl.role FROM interviews i
           JOIN pipeline_leads pl ON pl.id = i.lead_id WHERE i.id = ?""", (iid,)).fetchone()
    if not row:
        raise NotFound("Interview not found")
    d = dict(row)
    d["prep_items"] = json.loads(d.get("prep_items") or "[]")
    d["prep_kit"] = json.loads(d["prep_kit"]) if d.get("prep_kit") else None
    return d


def list_interviews(conn, *, start: str | None = None, end: str | None = None,
                    lead_id: int | None = None) -> list[dict]:
    where, args = [], []
    if start:
        where.append("i.start_at >= ?"); args.append(start)
    if end:
        where.append("i.start_at < ?"); args.append(end)
    if lead_id is not None:
        where.append("i.lead_id = ?"); args.append(lead_id)
    sql = "SELECT i.id FROM interviews i"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY i.start_at"
    return [_interview_row(conn, r["id"]) for r in conn.execute(sql, args).fetchall()]


def _interview_fields(data: dict, partial: bool) -> dict:
    out = {}
    for k in ("round", "location", "interviewers", "notes"):
        if k in data:
            out[k] = _clean(data[k])
    if "type" in data or not partial:
        out["type"] = _clean(data.get("type")) or "video"
        if out["type"] not in INTERVIEW_TYPES:
            raise Invalid(f"Type must be one of: {', '.join(INTERVIEW_TYPES)}")
    if "status" in data:
        out["status"] = _clean(data["status"]) or "scheduled"
        if out["status"] not in INTERVIEW_STATUSES:
            raise Invalid(f"Status must be one of: {', '.join(INTERVIEW_STATUSES)}")
    if "start_at" in data or not partial:
        if not _clean(data.get("start_at")):
            raise Invalid("Start time is required")
        out["start_at"] = _parse_dt(data["start_at"], "start_at")
    if _clean(data.get("end_at")):
        out["end_at"] = _parse_dt(data["end_at"], "end_at")
        if out.get("start_at") and out["end_at"] <= out["start_at"]:
            raise Invalid("End time must be after start time")
    if "prep_items" in data:
        items = data["prep_items"] or []
        if not isinstance(items, list):
            raise Invalid("prep_items must be a list")
        out["prep_items"] = json.dumps([
            {"text": str(i.get("text", "")).strip(), "done": bool(i.get("done"))}
            for i in items if isinstance(i, dict) and str(i.get("text", "")).strip()
        ])
    return out


def create_interview(conn, data: dict) -> dict:
    lead_id = data.get("lead_id")
    if not lead_id:
        raise Invalid("Application is required")
    _require_lead(conn, lead_id)
    f = _interview_fields(data, partial=False)
    f.setdefault("end_at", (datetime.fromisoformat(f["start_at"]) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"))
    cols = ["lead_id", *f]
    cur = conn.execute(
        f"INSERT INTO interviews ({', '.join(cols)}, created_at, updated_at) VALUES ({', '.join('?' * len(cols))}, ?, ?)",
        (lead_id, *f.values(), _now(), _now()))
    iid = cur.lastrowid
    log_activity(conn, entity_type="interview", entity_id=iid, lead_id=lead_id, type="interview_scheduled",
                 title=f"Interview scheduled: {f.get('round') or f['type'].replace('_', ' ')}",
                 detail=f["start_at"].replace("T", " "))
    conn.commit()
    return _interview_row(conn, iid)


def update_interview(conn, iid: int, data: dict) -> dict:
    before = _interview_row(conn, iid)
    f = _interview_fields(data, partial=True)
    if "end_at" in f and "start_at" not in f and f["end_at"] <= before["start_at"]:
        raise Invalid("End time must be after start time")
    if not f:
        return before
    conn.execute(f"UPDATE interviews SET {', '.join(f'{k} = ?' for k in f)}, updated_at = ? WHERE id = ?",
                 (*f.values(), _now(), iid))
    if f.get("status") and f["status"] != before["status"]:
        kind, title = f"interview_{f['status']}", f"Interview {f['status']}"
    elif set(f) == {"prep_items"}:
        kind, title = "interview_prep_updated", "Interview prep checklist updated"
    else:
        kind, title = "interview_updated", "Interview updated"
    log_activity(conn, entity_type="interview", entity_id=iid, lead_id=before["lead_id"], type=kind,
                 title=f"{title}: {before.get('round') or before['type']}", detail="Changed: " + ", ".join(f))
    conn.commit()
    return _interview_row(conn, iid)


def delete_interview(conn, iid: int) -> None:
    i = _interview_row(conn, iid)
    log_activity(conn, entity_type="interview", entity_id=iid, lead_id=i["lead_id"], type="interview_deleted",
                 title=f"Interview removed: {i.get('round') or i['type']}")
    conn.execute("DELETE FROM interviews WHERE id = ?", (iid,))
    conn.commit()


def save_prep_kit(conn, iid: int, kit: dict) -> dict:
    """Store an AI prep kit and seed the checklist (only if it is empty)."""
    i = _interview_row(conn, iid)
    items = i["prep_items"]
    if not items:
        items = [{"text": t, "done": False} for t in (kit.get("technical_checklist") or [])[:12] if isinstance(t, str)]
    conn.execute("UPDATE interviews SET prep_kit = ?, prep_items = ?, updated_at = ? WHERE id = ?",
                 (json.dumps(kit), json.dumps(items), _now(), iid))
    log_activity(conn, entity_type="interview", entity_id=iid, lead_id=i["lead_id"], type="interview_prep_generated",
                 title="Prep kit generated")
    conn.commit()
    return _interview_row(conn, iid)


def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _ics_fold(line: str) -> str:
    """Fold lines longer than 75 octets (RFC 5545 §3.1)."""
    out, b = [], line.encode()
    while len(b) > 75:
        cut = 75
        while (b[cut] & 0xC0) == 0x80:  # don't split a UTF-8 sequence
            cut -= 1
        out.append(b[:cut].decode()); b = b" " + b[cut:]
    out.append(b.decode())
    return "\r\n".join(out)


def _ics_dt(v: str) -> str:
    # Stored times are the user's local wall-clock time; emit floating local times.
    return datetime.fromisoformat(v).strftime("%Y%m%dT%H%M%S")


def interviews_to_ics(interviews: list[dict]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//coolkit//interviews//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for i in interviews:
        summary = f"{i.get('round') or 'Interview'}: {i.get('company') or ''} {('- ' + i['role']) if i.get('role') else ''}".strip()
        desc = "\n".join(x for x in [
            f"Type: {i['type'].replace('_', ' ')}" if i.get("type") else "",
            f"Interviewers: {i['interviewers']}" if i.get("interviewers") else "",
            i.get("notes") or "",
        ] if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:coolkit-interview-{i['id']}@coolkit",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_ics_dt(i['start_at'])}",
            f"DTEND:{_ics_dt(i.get('end_at') or i['start_at'])}",
            f"SUMMARY:{_ics_escape(summary)}",
        ]
        if i.get("location"):
            lines.append(f"LOCATION:{_ics_escape(i['location'])}")
        if desc:
            lines.append(f"DESCRIPTION:{_ics_escape(desc)}")
        lines.append("STATUS:CANCELLED" if i.get("status") == "cancelled" else "STATUS:CONFIRMED")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(l) for l in lines) + "\r\n"


# ─── Application record (lead) ───────────────────────────────────────────────

def crm_stage_of(lead: dict) -> str:
    return lead.get("crm_stage") or LEGACY_TO_CRM.get(lead.get("stage"), "applied")


def move_stage(conn, lead_id: int, stage: str) -> dict:
    if stage not in CRM_STAGES:
        raise Invalid(f"Stage must be one of: {', '.join(CRM_STAGES)}")
    row = conn.execute("SELECT * FROM pipeline_leads WHERE id = ?", (lead_id,)).fetchone()
    if not row:
        raise NotFound("Application not found")
    old = crm_stage_of(dict(row))
    if old == stage:
        return {"lead_id": lead_id, "stage": stage, "changed": False}
    legacy = CRM_TO_LEGACY[stage]
    conn.execute("UPDATE pipeline_leads SET crm_stage = ?, stage = ?, updated_at = datetime('now') WHERE id = ?",
                 (stage, legacy, lead_id))
    if stage == "applied" and not row["applied_at"]:
        conn.execute("UPDATE pipeline_leads SET applied_at = ? WHERE id = ?", (_now(), lead_id))
    # Keep the legacy pipeline timeline in step so existing screens still see it.
    conn.execute(
        "INSERT INTO pipeline_events (lead_id, event_type, title, content) VALUES (?, 'stage_change', ?, ?)",
        (lead_id, f"Status \u2192 {stage.title()}", f"Moved from {old} to {stage}"))
    log_activity(conn, entity_type="lead", entity_id=lead_id, lead_id=lead_id, type="stage_change",
                 title=f"Stage moved to {stage.title()}", detail=f"{old} \u2192 {stage}")
    conn.commit()
    return {"lead_id": lead_id, "stage": stage, "changed": True}


_LEAD_DETAIL_FIELDS = ("resume_version", "salary_expectation", "applied_at", "source")


def update_lead_details(conn, lead_id: int, data: dict) -> dict:
    _require_lead(conn, lead_id)
    f = {k: _clean(data.get(k)) for k in _LEAD_DETAIL_FIELDS if k in data}
    if f:
        conn.execute(f"UPDATE pipeline_leads SET {', '.join(f'{k} = ?' for k in f)}, updated_at = datetime('now') WHERE id = ?",
                     (*f.values(), lead_id))
        log_activity(conn, entity_type="lead", entity_id=lead_id, lead_id=lead_id, type="details_updated",
                     title="Application details updated", detail="Changed: " + ", ".join(f))
        conn.commit()
    return lead_crm(conn, lead_id)


def add_lead_entry(conn, lead_id: int, kind: str, content: str) -> dict:
    """Composer entry on the application record: note or logged call."""
    _require_lead(conn, lead_id)
    content = _clean(content)
    if not content:
        raise Invalid("Content is required")
    if kind == "note":
        conn.execute("INSERT INTO pipeline_notes (lead_id, content) VALUES (?, ?)", (lead_id, content))
        conn.execute("INSERT INTO pipeline_events (lead_id, event_type, title, content) VALUES (?, 'note', 'Note Added', ?)",
                     (lead_id, content))
        log_activity(conn, entity_type="lead", entity_id=lead_id, lead_id=lead_id, type="note", title="Note added", detail=content)
    elif kind == "call":
        log_activity(conn, entity_type="lead", entity_id=lead_id, lead_id=lead_id, type="call", title="Call logged", detail=content)
        conn.execute(
            """UPDATE contacts SET last_contacted = ? WHERE id IN (SELECT contact_id FROM lead_contacts WHERE lead_id = ?)""",
            (_now(), lead_id))
    else:
        raise Invalid("Entry kind must be note or call")
    conn.execute("UPDATE pipeline_leads SET updated_at = datetime('now') WHERE id = ?", (lead_id,))
    conn.commit()
    return {"lead_id": lead_id}


def lead_crm(conn, lead_id: int) -> dict:
    row = conn.execute(
        """SELECT id, stage, crm_stage, source, resume_version, salary_expectation, applied_at, created_at
           FROM pipeline_leads WHERE id = ?""", (lead_id,)).fetchone()
    if not row:
        raise NotFound("Application not found")
    lead = dict(row)
    lead["crm_stage"] = crm_stage_of(lead)
    if not lead.get("applied_at") and lead["crm_stage"] != "saved":
        lead["applied_at"] = lead.get("created_at")
    contacts = [dict(r) for r in conn.execute(
        """SELECT c.* FROM lead_contacts lc JOIN contacts c ON c.id = lc.contact_id
           WHERE lc.lead_id = ? ORDER BY c.name""", (lead_id,)).fetchall()]
    return {
        "lead": lead,
        "stages": list(CRM_STAGES[:5]),
        "contacts": contacts,
        "tasks": list_tasks(conn, lead_id=lead_id),
        "interviews": list_interviews(conn, lead_id=lead_id),
        "activities": list_activities(conn, lead_id=lead_id),
    }
