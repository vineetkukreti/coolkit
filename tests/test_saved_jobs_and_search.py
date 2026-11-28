"""Saved stage migration, /api/pipeline/save-job, and browser-free /api/search.

Run: pytest tests/test_saved_jobs_and_search.py -v
No network: search providers are replaced with fakes.
"""

import sqlite3
import time

import pytest
import requests

import db
from services import job_search


# ─── Migration ───────────────────────────────────────────────────────────────

OLD_PIPELINE_DDL = """
CREATE TABLE pipeline_leads (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER REFERENCES posts(id) ON DELETE CASCADE,
    outreach_id     INTEGER REFERENCES email_outreach(id),
    recipient_name  TEXT,
    recipient_email TEXT NOT NULL,
    role            TEXT,
    company         TEXT,
    location        TEXT,
    stage           TEXT DEFAULT 'applied' CHECK(stage IN ('applied', 'replied', 'interviewing', 'offer', 'rejected')),
    source          TEXT DEFAULT 'email',
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);
CREATE TABLE pipeline_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES pipeline_leads(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL, title TEXT, content TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE pipeline_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES pipeline_leads(id) ON DELETE CASCADE,
    content TEXT NOT NULL, created_at TEXT DEFAULT (datetime('now'))
);
"""


def _old_db(path):
    c = sqlite3.connect(path)
    c.executescript(OLD_PIPELINE_DDL)
    c.execute("INSERT INTO pipeline_leads (id, recipient_email, role, company, stage, created_at) "
              "VALUES (7, 'hr@acme.test', 'HRBP', 'Acme', 'interviewing', '2026-01-02 10:00:00')")
    c.execute("INSERT INTO pipeline_leads (id, recipient_email, role, company, stage) "
              "VALUES (9, 'jobs@beta.test', 'Engineer', 'Beta', 'applied')")
    c.execute("INSERT INTO pipeline_events (lead_id, event_type, title) VALUES (7, 'stage_change', 'x')")
    c.execute("INSERT INTO pipeline_notes (lead_id, content) VALUES (9, 'call back')")
    c.commit()
    c.close()


def test_migration_preserves_rows_and_allows_saved(tmp_path):
    path = tmp_path / "old.db"
    _old_db(path)

    conn = db.init_db(path)
    try:
        rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM pipeline_leads")}
        assert set(rows) == {7, 9}
        assert rows[7]["recipient_email"] == "hr@acme.test"
        assert rows[7]["stage"] == "interviewing"
        assert rows[7]["created_at"] == "2026-01-02 10:00:00"
        # Children survive the rebuild (no cascade delete) and stay linked.
        assert conn.execute("SELECT lead_id FROM pipeline_events").fetchone()[0] == 7
        assert conn.execute("SELECT lead_id FROM pipeline_notes").fetchone()[0] == 9
        # New shape: 'saved' allowed, email optional, job_url column present.
        conn.execute("INSERT INTO pipeline_leads (role, stage, job_url) VALUES ('HRBP', 'saved', 'https://x.test/1')")
        conn.commit()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO pipeline_leads (role, stage) VALUES ('x', 'bogus')")
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        # AUTOINCREMENT continues past old max id.
        assert conn.execute("SELECT MAX(id) FROM pipeline_leads").fetchone()[0] > 9
    finally:
        conn.close()


def test_migration_is_idempotent(tmp_path):
    path = tmp_path / "old.db"
    _old_db(path)
    db.init_db(path).close()
    conn = db.init_db(path)
    try:
        assert db.migrate_pipeline_leads(conn) is False
        assert conn.execute("SELECT COUNT(*) FROM pipeline_leads").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM pipeline_events").fetchone()[0] == 1
    finally:
        conn.close()


def test_fresh_db_needs_no_rebuild(tmp_path):
    conn = db.init_db(tmp_path / "fresh.db")
    try:
        assert db.migrate_pipeline_leads(conn) is False
    finally:
        conn.close()


# ─── save-job ────────────────────────────────────────────────────────────────

JOB = {"title": "HR Business Partner", "company": "Acme", "url": "https://jobs.lever.co/acme/123?utm_source=x",
       "location": "Pune, India", "platform": "Lever boards", "fit": 6.4}


def test_save_job_creates_saved_lead_and_dedupes(make_user, client):
    h, _ = make_user("saver@example.com")
    r = client.post("/api/pipeline/save-job", json=JOB, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stage"] == "saved" and body["duplicate"] is False

    again = client.post("/api/pipeline/save-job", json={**JOB, "url": "https://jobs.lever.co/acme/123"}, headers=h)
    assert again.json()["duplicate"] is True
    assert again.json()["lead_id"] == body["lead_id"]

    leads = client.get("/api/pipeline", headers=h).json()["leads"]
    assert len(leads) == 1
    assert leads[0]["stage"] == "saved" and leads[0]["recipient_email"] is None
    assert leads[0]["job_url"] == "https://jobs.lever.co/acme/123"
    assert client.get("/api/pipeline/stats", headers=h).json()["saved"] == 1

    journey = client.get("/api/journey", headers=h)
    if journey.status_code == 200:
        steps = {s["key"]: s["done"] for s in journey.json()["steps"]}
        assert steps["save"] is True
        assert steps["track"] is False  # a saved job isn't progress tracking


def test_save_job_requires_url(make_user, client):
    h, _ = make_user("bad@example.com")
    r = client.post("/api/pipeline/save-job", json={"title": "x", "url": "not-a-url"}, headers=h)
    assert r.status_code == 400
    assert r.json()["status"] == "error"


def test_saved_jobs_isolated_between_users(make_user, client):
    ha, _ = make_user("a-save@example.com")
    hb, _ = make_user("b-save@example.com")
    client.post("/api/pipeline/save-job", json=JOB, headers=ha)
    assert client.get("/api/pipeline", headers=hb).json()["total"] == 0
    # B saving the same URL is not a duplicate of A's lead.
    rb = client.post("/api/pipeline/save-job", json=JOB, headers=hb).json()
    assert rb["duplicate"] is False
    assert client.get("/api/pipeline", headers=ha).json()["total"] == 1


def test_saved_to_applied_logs_application(make_user, client):
    h, user = make_user("mover@example.com")
    lead_id = client.post("/api/pipeline/save-job", json=JOB, headers=h).json()["lead_id"]
    r = client.post("/api/pipeline/update-stage", json={"lead_id": lead_id, "stage": "applied"}, headers=h)
    assert r.status_code == 200, r.text
    leads = client.get("/api/pipeline", headers=h).json()["leads"]
    assert leads[0]["stage"] == "applied"
    apps = client.get("/api/applications", headers=h).json()["applications"]
    assert [a["job_url"] for a in apps] == ["https://jobs.lever.co/acme/123"]
    # The applications→pipeline import (part of /api/pipeline/sync, which also does
    # IMAP so isn't called here) must not create a second lead for this application.
    from routes.pipeline import _sync_applications_into_pipeline
    token = db.current_user_id.set(user["id"])
    try:
        conn = db.init_db()
        assert _sync_applications_into_pipeline(conn) == 0
        conn.close()
    finally:
        db.current_user_id.reset(token)
    assert client.get("/api/pipeline", headers=h).json()["total"] == 1


# ─── search aggregation ──────────────────────────────────────────────────────

def _j(title, company, loc, url, provider, remote=False, desc=""):
    return job_search._job(title, company, loc, url, desc, "", provider, remote)


def _fake_providers():
    def good(kw, loc, n):
        return [
            _j("HR Business Partner", "Acme", "Pune, India", "https://a.test/1", "Good"),
            _j("Senior HR Business Partner", "Beta", "Remote (Worldwide)", "https://b.test/2", "Good", True),
            _j("HR Business Partner", "Gamma", "Berlin, Germany", "https://c.test/3", "Good"),   # wrong location
            _j("Software Engineer", "Delta", "Pune, India", "https://d.test/4", "Good"),         # wrong keywords
        ]

    def dupe(kw, loc, n):
        return [_j("HR Business Partner", "Acme", "Pune, India", "https://a.test/1/?utm_source=x", "Dupe")]

    def broken(kw, loc, n):
        raise requests.ConnectionError("boom")

    def slow(kw, loc, n):
        time.sleep(3)
        return [_j("HR Business Partner", "Slow", "India", "https://s.test/1", "Slow")]

    return {"Good": good, "Dupe": dupe, "Broken": broken, "Slow": slow}


def test_search_aggregates_filters_dedupes_and_isolates_errors():
    cp = {"target_roles": ["HR Business Partner"], "skills": {"employee relations": 2},
          "locations": ["India"], "remote_pref": "any"}
    res = job_search.search("HR Business Partner", "India", cp=cp,
                            providers=_fake_providers(), overall_timeout=1)
    urls = sorted(j["url"] for j in res["jobs"])
    assert urls == ["https://a.test/1", "https://b.test/2"]
    prov = {p["name"]: p for p in res["providers"]}
    assert prov["Good"]["count"] == 2 and "error" not in prov["Good"]
    assert prov["Dupe"]["count"] == 0
    assert "boom" in prov["Broken"]["error"]
    assert "timed out" in prov["Slow"]["error"]
    for j in res["jobs"]:
        assert j["fit"] is not None and j["top_reason"]
    fits = [j["fit"] for j in res["jobs"]]
    assert fits == sorted(fits, reverse=True)


def test_location_and_keyword_matching():
    assert job_search.location_ok("Bangalore, Karnataka", "India")
    assert job_search.location_ok("Remote", "Pune / India")           # unrestricted remote
    assert not job_search.location_ok("Remote (United States)", "India")
    assert job_search.location_ok("Remote (United States)", "Remote")
    assert not job_search.location_ok("New York, NY", "Remote")
    terms = job_search.keyword_terms("HR Business Partner")
    assert job_search.keyword_relevance({"title": "Human Resources Business Partner"}, terms) == 1.0
    assert job_search.keyword_relevance({"title": "Three Business Partners"}, terms) == 0.0


def _search_with_fakes(client, h, monkeypatch, calls):
    import routes.jobs as rj
    monkeypatch.setattr(job_search, "default_providers", _fake_providers)
    monkeypatch.setattr(job_search, "OVERALL_TIMEOUT", 1)

    def fake_linkedin(kw, loc, n):
        calls.append(kw)
        return [{"title": "HR Business Partner", "company": "LI Co", "location": "India",
                 "url": "https://linkedin.test/1", "platform": "LinkedIn", "match_score": 3}]
    monkeypatch.setattr(rj, "scrape_linkedin", fake_linkedin)
    orig = job_search.search
    monkeypatch.setattr(job_search, "search",
                        lambda *a, **k: orig(*a, **{**k, "overall_timeout": 1}))
    return client.post("/api/search", json={"keywords": "HR Business Partner", "location": "India",
                                             "platforms": ["linkedin", "naukri", "wellfound"]}, headers=h)


def test_search_route_non_owner_never_uses_linkedin(make_user, client, monkeypatch):
    make_user("owner@example.com")                  # user 1 = legacy owner
    h, _ = make_user("hrbp@example.com")            # non-owner
    calls = []
    r = _search_with_fakes(client, h, monkeypatch, calls)
    assert r.status_code == 200, r.text
    body = r.json()
    assert calls == []
    assert body["linkedin_available"] is False
    assert body["total"] == 2 == len(body["jobs"])
    assert all(not j.get("is_search_link") for j in body["jobs"])
    assert {l["name"] for l in body["search_links"]} == {"Naukri", "Wellfound"}
    assert "LinkedIn" not in {p["name"] for p in body["providers"]}


def test_search_route_owner_keeps_linkedin(make_user, client, monkeypatch):
    h, _ = make_user("owner2@example.com")          # first user = owner
    calls = []
    body = _search_with_fakes(client, h, monkeypatch, calls).json()
    assert calls == ["HR Business Partner"]
    prov = {p["name"]: p for p in body["providers"]}
    assert prov["LinkedIn"]["count"] == 1
    assert any(j["url"] == "https://linkedin.test/1" for j in body["jobs"])
