"""Job-search CRM: contacts, tasks, interviews, activity timeline, .ics, import.

Run: pytest tests/test_crm.py -v
"""

import db


def _seed(user_id, sql_rows):
    """Run raw inserts against the given user's private DB."""
    token = db.current_user_id.set(user_id)
    try:
        conn = db.init_db()
        try:
            ids = [conn.execute(sql, args).lastrowid for sql, args in sql_rows]
            conn.commit()
            return ids
        finally:
            conn.close()
    finally:
        db.current_user_id.reset(token)


def _lead(user_id, email="jane.doe@acme.test", company="Acme", role="ML Engineer", stage="applied"):
    return _seed(user_id, [(
        "INSERT INTO pipeline_leads (recipient_email, recipient_name, company, role, stage) VALUES (?, ?, ?, ?, ?)",
        (email, "Jane Doe", company, role, stage),
    )])[0]


# ─── Contacts CRUD ───────────────────────────────────────────────────────────

def test_contact_crud(make_user, client):
    h, _ = make_user("crm-a@example.com")
    r = client.post("/api/contacts", headers=h, json={"name": "Ravi K", "email": "Ravi@Corp.test",
                                                      "company": "Corp", "relationship": "hiring_manager"})
    assert r.status_code == 200, r.text
    c = r.json()["contact"]
    assert c["email"] == "ravi@corp.test" and c["relationship"] == "hiring_manager"
    assert any(a["type"] == "contact_created" for a in c["activities"])

    # Duplicate email (case-insensitive) rejected
    dup = client.post("/api/contacts", headers=h, json={"name": "Other", "email": "RAVI@corp.test"})
    assert dup.status_code == 400

    assert client.post("/api/contacts", headers=h, json={"name": ""}).status_code == 400
    assert client.post("/api/contacts", headers=h, json={"name": "X", "relationship": "boss"}).status_code == 400

    r = client.patch(f"/api/contacts/{c['id']}", headers=h, json={"title": "Head of ML"})
    assert r.json()["contact"]["title"] == "Head of ML"
    assert any(a["type"] == "contact_updated" for a in r.json()["contact"]["activities"])

    lst = client.get("/api/contacts?segment=hiring_managers", headers=h).json()
    assert lst["total"] == 1 and lst["counts"]["hiring_managers"] == 1
    assert client.get("/api/contacts?segment=recruiters", headers=h).json()["total"] == 0
    assert client.get("/api/contacts?q=corp", headers=h).json()["total"] == 1
    assert client.get("/api/contacts?q=nomatch", headers=h).json()["total"] == 0

    r = client.post(f"/api/contacts/{c['id']}/interactions", headers=h, json={"kind": "call", "notes": "Intro call"})
    assert r.json()["contact"]["last_contacted"]
    assert any(a["type"] == "interaction_call" for a in r.json()["contact"]["activities"])

    assert client.delete(f"/api/contacts/{c['id']}", headers=h).status_code == 200
    assert client.get(f"/api/contacts/{c['id']}", headers=h).status_code == 404


def test_link_contact_to_lead(make_user, client):
    h, u = make_user("crm-link@example.com")
    lead_id = _lead(u["id"])
    c = client.post("/api/contacts", headers=h, json={"name": "Sam", "lead_id": lead_id}).json()["contact"]
    assert [l["id"] for l in c["leads"]] == [lead_id]
    rec = client.get(f"/api/crm/leads/{lead_id}", headers=h).json()
    assert [x["id"] for x in rec["contacts"]] == [c["id"]]
    assert any(a["type"] == "contact_linked" for a in rec["activities"])
    assert client.delete(f"/api/contacts/{c['id']}/leads/{lead_id}", headers=h).status_code == 200
    assert client.get(f"/api/crm/leads/{lead_id}", headers=h).json()["contacts"] == []


# ─── Tasks CRUD ──────────────────────────────────────────────────────────────

def test_task_crud_and_activity(make_user, client):
    h, u = make_user("crm-task@example.com")
    lead_id = _lead(u["id"])
    t = client.post("/api/tasks", headers=h, json={"title": "Send portfolio", "due": "2026-12-01", "lead_id": lead_id}).json()["task"]
    assert t["done"] == 0
    assert client.post("/api/tasks", headers=h, json={"title": "  "}).status_code == 400
    assert client.post("/api/tasks", headers=h, json={"title": "x", "lead_id": 99999}).status_code == 404

    # Standalone task (no lead) is allowed
    assert client.post("/api/tasks", headers=h, json={"title": "Update CV"}).status_code == 200

    done = client.patch(f"/api/tasks/{t['id']}", headers=h, json={"done": True}).json()["task"]
    assert done["done"] == 1 and done["done_at"]
    assert len(client.get(f"/api/tasks?lead_id={lead_id}&include_done=false", headers=h).json()["tasks"]) == 0
    assert client.delete(f"/api/tasks/{t['id']}", headers=h).status_code == 200

    types = [a["type"] for a in client.get(f"/api/crm/leads/{lead_id}", headers=h).json()["activities"]]
    assert {"task_created", "task_completed", "task_deleted"} <= set(types)


# ─── Interviews CRUD + .ics ──────────────────────────────────────────────────

def test_interview_crud(make_user, client):
    h, u = make_user("crm-int@example.com")
    lead_id = _lead(u["id"])
    r = client.post("/api/interviews", headers=h, json={
        "lead_id": lead_id, "round": "Tech screen", "type": "video",
        "start_at": "2026-12-02T10:00", "interviewers": "A. Smith, B. Lee",
        "prep_items": [{"text": "Review system design"}, {"text": ""}],
    })
    assert r.status_code == 200, r.text
    i = r.json()["interview"]
    assert i["end_at"] == "2026-12-02T11:00"  # defaults to 1h
    assert i["prep_items"] == [{"text": "Review system design", "done": False}]
    assert i["company"] == "Acme"

    assert client.post("/api/interviews", headers=h, json={"lead_id": lead_id}).status_code == 400
    assert client.post("/api/interviews", headers=h, json={"lead_id": lead_id, "start_at": "2026-12-02T10:00",
                                                           "end_at": "2026-12-02T09:00"}).status_code == 400
    assert client.post("/api/interviews", headers=h, json={"lead_id": 4242, "start_at": "2026-12-02T10:00"}).status_code == 404

    wk = client.get("/api/interviews?start=2026-11-30&end=2026-12-07", headers=h).json()["interviews"]
    assert [x["id"] for x in wk] == [i["id"]]
    assert client.get("/api/interviews?start=2027-01-01", headers=h).json()["interviews"] == []

    upd = client.patch(f"/api/interviews/{i['id']}", headers=h, json={"status": "completed"}).json()["interview"]
    assert upd["status"] == "completed"
    assert client.patch(f"/api/interviews/{i['id']}", headers=h, json={"status": "bogus"}).status_code == 400

    assert client.delete(f"/api/interviews/{i['id']}", headers=h).status_code == 200
    types = [a["type"] for a in client.get(f"/api/crm/leads/{lead_id}", headers=h).json()["activities"]]
    assert {"interview_scheduled", "interview_completed", "interview_deleted"} <= set(types)


def test_ics_export_is_valid(make_user, client):
    h, u = make_user("crm-ics@example.com")
    lead_id = _lead(u["id"], company="Acme, Inc; Labs")
    client.post("/api/interviews", headers=h, json={
        "lead_id": lead_id, "round": "Onsite", "type": "onsite", "start_at": "2026-12-03T14:30",
        "end_at": "2026-12-03T16:00", "location": "12 Main St, Floor 3",
        "notes": "Bring ID\n" + "long note " * 20,
    })
    r = client.get("/api/interviews/export.ics", headers=h)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    text = r.text
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    lines = text.split("\r\n")
    assert "VERSION:2.0" in lines and any(l.startswith("PRODID:") for l in lines)
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert "DTSTART:20261203T143000" in lines and "DTEND:20261203T160000" in lines
    assert all(len(l.encode()) <= 75 for l in lines)
    # Unfold and check escaping of commas/semicolons
    unfolded = text.replace("\r\n ", "")
    assert "SUMMARY:Onsite: Acme\\, Inc\\; Labs - ML Engineer" in unfolded
    assert "LOCATION:12 Main St\\, Floor 3" in unfolded
    assert "\\n" in unfolded.split("DESCRIPTION:")[1]
    assert any(l.startswith("UID:") for l in lines) and any(l.startswith("DTSTAMP:") for l in lines)

    # Optional parse with the icalendar library if installed
    try:
        import icalendar
    except ImportError:
        return
    cal = icalendar.Calendar.from_ical(text)
    assert len(cal.walk("VEVENT")) == 1


# ─── Stage moves log activity ────────────────────────────────────────────────

def test_stage_move_logs_activity(make_user, client):
    h, u = make_user("crm-stage@example.com")
    lead_id = _lead(u["id"])
    assert client.get(f"/api/crm/leads/{lead_id}", headers=h).json()["lead"]["crm_stage"] == "applied"

    r = client.post(f"/api/crm/leads/{lead_id}/stage", headers=h, json={"stage": "screening"})
    assert r.status_code == 200 and r.json()["changed"] is True
    rec = client.get(f"/api/crm/leads/{lead_id}", headers=h).json()
    assert rec["lead"]["crm_stage"] == "screening" and rec["lead"]["stage"] == "replied"
    act = [a for a in rec["activities"] if a["type"] == "stage_change"]
    assert len(act) == 1 and act[0]["detail"] == "applied → screening"
    # Legacy timeline also gets an event so the old pipeline views stay consistent
    legacy = client.get(f"/api/pipeline/lead/{lead_id}", headers=h).json()["events"]
    assert any(e["event_type"] == "stage_change" for e in legacy)

    # Same-stage move is a no-op, invalid stage is rejected
    assert client.post(f"/api/crm/leads/{lead_id}/stage", headers=h, json={"stage": "screening"}).json()["changed"] is False
    assert client.post(f"/api/crm/leads/{lead_id}/stage", headers=h, json={"stage": "nope"}).status_code == 400

    # Legacy endpoint also writes CRM activity and syncs the stepper stage
    client.post("/api/pipeline/update-stage", headers=h, json={"lead_id": lead_id, "stage": "interviewing"})
    rec = client.get(f"/api/crm/leads/{lead_id}", headers=h).json()
    assert rec["lead"]["crm_stage"] == "interview"
    assert len([a for a in rec["activities"] if a["type"] == "stage_change"]) == 2


def test_lead_details_and_entries(make_user, client):
    h, u = make_user("crm-det@example.com")
    lead_id = _lead(u["id"])
    r = client.patch(f"/api/crm/leads/{lead_id}", headers=h, json={"resume_version": "v3-ml", "salary_expectation": "40 LPA"})
    assert r.json()["lead"]["resume_version"] == "v3-ml"
    assert client.post(f"/api/crm/leads/{lead_id}/entries", headers=h, json={"kind": "call", "content": "Spoke to HR"}).status_code == 200
    assert client.post(f"/api/crm/leads/{lead_id}/entries", headers=h, json={"kind": "note", "content": "Good fit"}).status_code == 200
    assert client.post(f"/api/crm/leads/{lead_id}/entries", headers=h, json={"kind": "note", "content": " "}).status_code == 400
    types = [a["type"] for a in client.get(f"/api/crm/leads/{lead_id}", headers=h).json()["activities"]]
    assert {"details_updated", "call", "note"} <= set(types)
    assert client.get(f"/api/pipeline/lead/{lead_id}", headers=h).json()["notes"][0]["content"] == "Good fit"


# ─── Import dedupe ───────────────────────────────────────────────────────────

def test_import_dedupes_by_email(make_user, client):
    h, u = make_user("crm-imp@example.com")
    _seed(u["id"], [
        ("INSERT INTO email_outreach (recipient_email, company, status, sent_at) VALUES (?, ?, 'sent', ?)",
         ("Jane.Doe@acme.test", "Acme", "2026-11-01 10:00:00")),
        ("INSERT INTO email_outreach (recipient_email, company, status, sent_at) VALUES (?, ?, 'sent', ?)",
         ("jane.doe@acme.test", "Acme", "2026-11-05 10:00:00")),
        ("INSERT INTO email_outreach (recipient_email, company, status) VALUES (?, ?, 'sent')",
         ("hr@beta.test", "Beta")),
        ("INSERT INTO email_outreach (recipient_email, status) VALUES (?, 'sent')", ("not-an-email",)),
    ])
    lead_id = _lead(u["id"], email="jane.doe@acme.test")
    _lead(u["id"], email="application@portal.test")  # synthetic, skipped
    # Pre-existing manual contact with the same email as one import source
    client.post("/api/contacts", headers=h, json={"name": "Beta HR", "email": "HR@beta.test", "relationship": "recruiter"})

    r = client.post("/api/contacts/import", headers=h).json()
    assert r["created"] == 1 and r["existing"] == 1 and r["linked"] == 1

    contacts = client.get("/api/contacts", headers=h).json()["contacts"]
    emails = sorted(c["email"] for c in contacts)
    assert emails == ["hr@beta.test", "jane.doe@acme.test"]
    jane = next(c for c in contacts if c["email"] == "jane.doe@acme.test")
    assert jane["name"] == "Jane Doe"
    assert jane["last_contacted"] == "2026-11-05 10:00:00"
    assert [l["id"] for l in jane["leads"]] == [lead_id]
    beta = next(c for c in contacts if c["email"] == "hr@beta.test")
    assert beta["name"] == "Beta HR"  # not overwritten

    # Re-running is idempotent
    r2 = client.post("/api/contacts/import", headers=h).json()
    assert r2["created"] == 0 and r2["linked"] == 0
    assert len(client.get("/api/contacts", headers=h).json()["contacts"]) == 2


# ─── Per-user isolation ──────────────────────────────────────────────────────

def test_crm_is_isolated_per_user(make_user, client):
    ha, ua = make_user("iso-a@example.com")
    hb, ub = make_user("iso-b@example.com")
    lead_a = _lead(ua["id"])
    c = client.post("/api/contacts", headers=ha, json={"name": "A's contact", "email": "x@a.test"}).json()["contact"]
    t = client.post("/api/tasks", headers=ha, json={"title": "A task", "lead_id": lead_a}).json()["task"]
    i = client.post("/api/interviews", headers=ha, json={"lead_id": lead_a, "start_at": "2026-12-02T10:00"}).json()["interview"]

    # B sees nothing
    assert client.get("/api/contacts", headers=hb).json()["total"] == 0
    assert client.get("/api/tasks", headers=hb).json()["tasks"] == []
    assert client.get("/api/interviews", headers=hb).json()["interviews"] == []
    assert "VEVENT" not in client.get("/api/interviews/export.ics", headers=hb).text

    # B cannot read, modify or delete A's rows by id
    assert client.get(f"/api/contacts/{c['id']}", headers=hb).status_code == 404
    assert client.patch(f"/api/contacts/{c['id']}", headers=hb, json={"name": "pwn"}).status_code == 404
    assert client.patch(f"/api/tasks/{t['id']}", headers=hb, json={"done": True}).status_code == 404
    assert client.delete(f"/api/interviews/{i['id']}", headers=hb).status_code == 404
    assert client.get(f"/api/crm/leads/{lead_a}", headers=hb).status_code == 404
    assert client.post(f"/api/crm/leads/{lead_a}/stage", headers=hb, json={"stage": "offer"}).status_code == 404

    # Same email can exist independently for B
    assert client.post("/api/contacts", headers=hb, json={"name": "B's", "email": "x@a.test"}).status_code == 200

    # A's data intact
    assert client.get(f"/api/contacts/{c['id']}", headers=ha).json()["contact"]["name"] == "A's contact"
    assert [x["id"] for x in client.get("/api/tasks", headers=ha).json()["tasks"]] == [t["id"]]
    assert client.get(f"/api/crm/leads/{lead_a}", headers=ha).json()["lead"]["crm_stage"] == "applied"


def test_crm_requires_auth(client):
    for path in ("/api/contacts", "/api/tasks", "/api/interviews", "/api/interviews/export.ics"):
        assert client.get(path).status_code == 401
