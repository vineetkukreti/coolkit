"""Today next-actions ranking, Discover why-match, per-user Documents."""

from datetime import datetime, timedelta, timezone

import db
from services.discover import why_match
from services.today import collect_actions, rank_actions


def _as_user(uid, fn):
    tok = db.current_user_id.set(uid)
    try:
        conn = db.init_db()
        try:
            return fn(conn)
        finally:
            conn.close()
    finally:
        db.current_user_id.reset(tok)


# ── Ranking (pure) ───────────────────────────────────────────────────────────

def test_rank_orders_reply_prep_followup_apply_stale():
    items = [
        {"id": "s", "kind": "stale", "lead_id": 1, "age_days": 20, "title": "s"},
        {"id": "a", "kind": "apply", "lead_id": None, "fit": 90, "age_days": 1, "title": "a"},
        {"id": "f", "kind": "followup", "lead_id": 2, "age_days": 9, "title": "f"},
        {"id": "r", "kind": "reply", "lead_id": 3, "age_days": 0, "title": "r"},
        {"id": "p", "kind": "prep", "lead_id": 4, "age_days": 2, "title": "p"},
    ]
    assert [i["id"] for i in rank_actions(items)] == ["r", "p", "f", "a", "s"]


def test_rank_older_followup_first_and_higher_fit_first():
    items = [
        {"id": "f1", "kind": "followup", "lead_id": 1, "age_days": 8, "title": "x"},
        {"id": "f2", "kind": "followup", "lead_id": 2, "age_days": 15, "title": "x"},
        {"id": "a1", "kind": "apply", "lead_id": None, "fit": 70, "age_days": 0, "title": "x"},
        {"id": "a2", "kind": "apply", "lead_id": None, "fit": 95, "age_days": 0, "title": "x"},
    ]
    assert [i["id"] for i in rank_actions(items)] == ["f2", "f1", "a2", "a1"]


def test_rank_dedupes_per_lead_and_filters_groups():
    items = [
        {"id": "stale-1", "kind": "stale", "lead_id": 1, "age_days": 20, "title": "x"},
        {"id": "fu-1", "kind": "followup", "lead_id": 1, "age_days": 10, "title": "x"},
        {"id": "a", "kind": "apply", "lead_id": None, "fit": 80, "age_days": 0, "title": "x"},
        {"id": "p", "kind": "prep", "lead_id": 2, "age_days": 0, "title": "x"},
    ]
    ranked = rank_actions(items)
    assert [i["id"] for i in ranked] == ["p", "fu-1", "a"]          # stale-1 folded into fu-1
    assert [i["id"] for i in rank_actions(items, "apply")] == ["a"]
    assert [i["id"] for i in rank_actions(items, "prep")] == ["p"]
    assert [i["id"] for i in rank_actions(items, "followups")] == ["fu-1"]


def test_collect_actions_from_db(tmp_data):
    def seed(conn):
        old = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO email_outreach (id, recipient_email, status, sent_at, company, role) "
                     "VALUES (1, 'a@x.test', 'sent', ?, 'Acme', 'Engineer')", (old,))
        conn.execute("INSERT INTO pipeline_leads (id, outreach_id, recipient_email, company, role, stage, updated_at) "
                     "VALUES (1, 1, 'a@x.test', 'Acme', 'Engineer', 'applied', ?)", (old,))
        conn.execute("INSERT INTO pipeline_leads (id, recipient_email, company, role, stage) "
                     "VALUES (2, 'b@y.test', 'Beta', 'Analyst', 'interviewing')")
        conn.execute("INSERT INTO email_outreach (id, recipient_email, status, sent_at, reply_detected_at, reply_type) "
                     "VALUES (3, 'c@z.test', 'replied', ?, datetime('now'), 'interview')", (old,))
        conn.commit()
        return rank_actions(collect_actions(conn))
    ranked = _as_user(901, seed)
    kinds = [i["kind"] for i in ranked]
    assert kinds == ["reply", "prep", "followup"]   # lead 1's stale item folded into its follow-up
    assert ranked[2]["action"]["label"] == "Draft with AI"


def test_next_actions_endpoint_is_per_user(make_user, client):
    ha, ua = make_user("today-a@example.com")
    hb, ub = make_user("today-b@example.com")
    _as_user(ua["id"], lambda c: (c.execute(
        "INSERT INTO pipeline_leads (recipient_email, company, role, stage) VALUES ('x@a.test','A','R','interviewing')"),
        c.commit()))
    ra = client.get("/api/today/next-actions", headers=ha).json()
    rb = client.get("/api/today/next-actions", headers=hb).json()
    assert ra["counts"]["prep"] == 1 and rb["counts"]["all"] == 0
    assert client.get("/api/today/summary", headers=ha).json()["interviews_scheduled"] == 1
    assert client.get("/api/today/next-actions?group=bogus", headers=ha).status_code == 400


# ── Why you match ────────────────────────────────────────────────────────────

CP = {"target_roles": ["Data Analyst"], "skills": {"sql": 3, "python": 2, "tableau": 1},
      "locations": ["Berlin"], "remote_pref": "hybrid", "years_experience": 2, "seniority": "mid"}


def test_why_match_bullets():
    job = {"title": "Senior Data Analyst", "company": "Shop", "location": "Berlin, Germany",
           "description": "We use SQL and Python daily. Docker and AWS a plus."}
    r = why_match(job, CP)
    assert r["status"] == "ok"
    assert 3 <= len(r["bullets"]) <= 5
    kinds = [b["kind"] for b in r["bullets"]]
    for k in ("skills", "seniority", "location"):
        assert k in kinds
    assert r["matched_skills"][:2] == ["sql", "python"]
    assert "docker" in r["gaps"] and "aws" in r["gaps"]
    sen = next(b for b in r["bullets"] if b["kind"] == "seniority")
    assert sen["tone"] == "warning"           # senior title vs mid/2 years
    loc = next(b for b in r["bullets"] if b["kind"] == "location")
    assert "your locations" in loc["text"]
    assert 0 <= r["fit"] <= 100


def test_why_match_better_job_scores_higher_and_needs_profile():
    good = why_match({"title": "Data Analyst", "location": "Berlin", "description": "sql python tableau"}, CP)
    bad = why_match({"title": "Nurse", "location": "Tokyo onsite", "description": "patient care"}, CP)
    assert good["fit"] > bad["fit"]
    empty = why_match({"title": "Data Analyst"}, {})
    assert empty["status"] == "needs_profile" and len(empty["bullets"]) == 1


def test_prepare_creates_lead_once(make_user, client):
    h, _ = make_user("prep@example.com")
    job = {"url": "https://jobs.test/1", "title": "Analyst", "company": "Co", "location": "Remote"}
    r1 = client.post("/api/discover/prepare", json={"job": job}, headers=h).json()
    r2 = client.post("/api/discover/prepare", json={"job": job}, headers=h).json()
    assert r1["status"] == "ok" and r1["lead_id"] == r2["lead_id"] and r1["created"] and not r2["created"]
    assert client.post("/api/discover/prepare", json={"job": {"title": "x"}}, headers=h).status_code == 400


# ── Documents ────────────────────────────────────────────────────────────────

def test_document_versions_are_per_user(make_user, client):
    ha, _ = make_user("docs-a@example.com")
    hb, _ = make_user("docs-b@example.com")
    for _ in range(2):
        assert client.post("/api/documents/resume-version", json={"role": "Data Analyst", "latex": "\\documentclass{article}"},
                           headers=ha).json()["status"] == "ok"
    up = client.post("/api/documents/upload", headers=ha, data={"kind": "offer_letter"},
                     files={"file": ("offer.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert up.status_code == 200, up.text

    da = client.get("/api/documents", headers=ha).json()
    db_ = client.get("/api/documents", headers=hb).json()
    gen = [d for d in da["resumes"] if d["source"] == "generated"]
    assert [d["name"] for d in gen] == ["Data Analyst v2", "Data Analyst v1"]
    assert all(d["role"] == "Data Analyst" and d["created_at"] for d in gen)
    assert [d["kind"] for d in da["others"]] == ["offer_letter"]
    assert db_["resumes"] == [] and db_["others"] == []

    # B cannot fetch or delete A's document
    doc_id = gen[0]["id"]
    assert client.get(f"/api/documents/{doc_id}/file", headers=hb).status_code == 404
    assert client.delete(f"/api/documents/{doc_id}", headers=hb).status_code == 404
    got = client.get(f"/api/documents/{doc_id}/file", headers=ha)
    assert got.status_code == 200 and b"documentclass" in got.content
    assert client.delete(f"/api/documents/{doc_id}", headers=ha).status_code == 200


def test_document_upload_rejects_bad_type(make_user, client):
    h, _ = make_user("docs-c@example.com")
    r = client.post("/api/documents/upload", headers=h, data={"kind": "other"},
                    files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_prepared_job_is_saved_not_applied_and_seeds_studio(make_user, client):
    h, _ = make_user("seed@example.com")
    job = {"url": "https://jobs.test/fde", "title": "Forward Deployed Engineer", "company": "Acme",
           "description": "Python, FastAPI and Kubernetes. Work on-site with customers."}
    lead_id = client.post("/api/discover/prepare", json={"job": job}, headers=h).json()["lead_id"]

    studio = client.get(f"/api/studio/{lead_id}", headers=h).json()
    jd = studio.get("jd_text") or (studio.get("studio") or {}).get("jd_text")
    assert jd and "Kubernetes" in jd

    funnel = {s["stage"].lower(): s["count"] for s in client.get("/api/insights/overview", headers=h).json()["funnel"]}
    assert funnel["saved"] == 1 and funnel["applied"] == 0
