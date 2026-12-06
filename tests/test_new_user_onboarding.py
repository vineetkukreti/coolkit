"""New-user walkthrough fixes: owner-only shared browser, capabilities, journey,
resume suggestions without AI, SPA fallback, profile-defaulted search.

Run: pytest tests/test_new_user_onboarding.py -v
"""

import shutil

import pytest

import db
import user_settings as us


@pytest.fixture(autouse=True)
def isolated(tmp_data, monkeypatch):
    monkeypatch.delenv("COOLKIT_SECRET_KEY", raising=False)
    monkeypatch.setattr(us, "SECRET_KEY_PATH", tmp_data / ".secret_key")
    monkeypatch.setattr(us, "_fernet", None)
    us._invalidate_career_cache()
    yield
    us._invalidate_career_cache()


@pytest.fixture
def owner_and_guest(make_user, monkeypatch):
    """(owner_headers, owner, guest_headers, guest) with the owner as legacy owner."""
    ho, owner = make_user("owner@example.com")
    hg, guest = make_user("guest@example.com")
    monkeypatch.setenv("COOLKIT_LEGACY_USER_ID", str(owner["id"]))
    us._invalidate_career_cache()
    return ho, owner, hg, guest


def _as(uid, fn, *a, **k):
    tok = db.current_user_id.set(uid)
    us._invalidate_career_cache()
    try:
        return fn(*a, **k)
    finally:
        db.current_user_id.reset(tok)
        us._invalidate_career_cache()


def _assert_owner_only(r):
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["status"] == "error" and body["code"] == "browser_owner_only"
    assert "browser extension" in body["message"]


# ─── 1. Shared browser is owner-only ────────────────────────────────────────

@pytest.mark.parametrize("path", ["/api/browser/start", "/api/browser/login",
                                  "/api/browser/check-login", "/api/browser/stop"])
def test_guest_cannot_control_shared_browser(client, owner_and_guest, monkeypatch, path):
    _, _, hg, _ = owner_and_guest
    import routes.browser as rb
    called = []
    monkeypatch.setattr(rb, "_run_on_browser_thread", lambda *a, **k: called.append(a))
    _assert_owner_only(client.post(path, headers=hg))
    assert called == []  # never reached the browser thread


def test_browser_status_hidden_for_guest_visible_for_owner(client, owner_and_guest):
    ho, _, hg, _ = owner_and_guest
    g = client.get("/api/browser/status", headers=hg)
    assert g.status_code == 200 and g.json() == {"status": "unavailable", "available": False}
    o = client.get("/api/browser/status", headers=ho).json()
    assert o["available"] is True and "running" in o and "logged_in" in o


def test_owner_passes_browser_gate(client, owner_and_guest, monkeypatch):
    ho, *_ = owner_and_guest
    import routes.browser as rb
    monkeypatch.setattr(rb, "_run_on_browser_thread", lambda *a, **k: None)
    r = client.post("/api/browser/stop", headers=ho)
    assert r.status_code == 200 and r.json()["status"] == "stopped"


def test_guest_blocked_from_browser_scrapers_but_api_sources_allowed(client, owner_and_guest, monkeypatch):
    _, _, hg, _ = owner_and_guest
    for src in (["linkedin"], ["linkedin_feed"], ["remoteok", "linkedin"]):
        _assert_owner_only(client.post("/api/scraper/start", headers=hg, json={"sources": src}))
    # API-only source is not gated (don't actually scrape: stub the coordinator).
    import routes.scraper as rs
    monkeypatch.setattr(rs, "_scraper_coordinator", lambda *a, **k: None)
    r = client.post("/api/scraper/start", headers=hg, json={"sources": ["remoteok"]})
    assert r.status_code == 200 and r.json()["status"] == "started"
    with rs._scraper_lock:
        rs.scraper_state.update(running=False, status="idle")
        rs.scraper_state.get("active_sources", set()).clear()


def test_guest_blocked_from_linkedin_profile_scan_and_easy_apply_review(client, owner_and_guest):
    _, _, hg, _ = owner_and_guest
    _assert_owner_only(client.post("/api/resume-builder/scan", headers=hg))
    _assert_owner_only(client.post("/api/auto-apply/review", headers=hg, json={"decision": "submit"}))


def test_guest_auto_apply_never_gets_shared_page(client, owner_and_guest, monkeypatch):
    _, _, hg, guest = owner_and_guest
    from services import auto_apply as aa
    from services.browser_service import browser_state
    monkeypatch.setitem(browser_state, "page", object())  # owner's live page
    seen = {}
    RealEngine = aa.AutoApplyEngine

    class FakeEngine:
        def __init__(self, conn, page=None, may_use_browser=None):
            seen["page"] = page
            seen["may_use_browser"] = may_use_browser

        def run(self, n):
            seen["ran"] = True

    monkeypatch.setattr(aa, "AutoApplyEngine", FakeEngine)
    monkeypatch.setitem(aa.auto_apply_state, "running", False)
    r = client.post("/api/auto-apply/start", headers=hg, json={"max_applications": 1})
    assert r.json()["status"] == "started"
    import time
    for _ in range(50):
        if "ran" in seen:
            break
        time.sleep(0.02)
    assert seen.get("ran") and seen["page"] is None
    assert seen["may_use_browser"] is False  # guest can never pick up the page mid-run
    aa.auto_apply_state["running"] = False
    # Defence in depth: the Easy Apply path itself refuses a non-owner.
    eng = RealEngine.__new__(RealEngine)
    res = _as(guest["id"], RealEngine._easy_apply, eng, {"role": "x"})
    assert res["status"] == "failed"


# ─── 2. Capabilities ────────────────────────────────────────────────────────

def test_capabilities_fresh_guest_and_owner(client, owner_and_guest, tmp_path):
    ho, _, hg, guest = owner_and_guest
    g = client.get("/api/me/capabilities", headers=hg)
    assert g.status_code == 200
    assert g.json() == {"status": "ok", "browser_automation": False, "mailbox_configured": False,
                        "ai_configured": False, "profile_complete": False, "resume_uploaded": False}
    assert client.get("/api/me/capabilities", headers=ho).json()["browser_automation"] is True
    assert client.get("/api/me/capabilities", headers=ho).json()["ai_configured"] is True

    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    _as(guest["id"], us.save_profile, {"resume_path": str(resume)})
    _as(guest["id"], us.save_ai_key, "gemini", "g-key-123")
    _as(guest["id"], us.save_smtp_config, "smtp.example.com", 587, "me@example.com", "pw", "me@example.com", "Me")
    client.put("/api/settings/career-profile", headers=hg,
               json={"target_roles": ["Nurse"], "skills": ["patient care"], "remote_pref": "any"})
    g2 = client.get("/api/me/capabilities", headers=hg).json()
    assert g2["resume_uploaded"] and g2["ai_configured"] and g2["mailbox_configured"] and g2["profile_complete"]
    assert g2["browser_automation"] is False


# ─── 3. Journey ─────────────────────────────────────────────────────────────

def test_journey_fresh_user_then_progress(client, owner_and_guest):
    _, _, hg, guest = owner_and_guest
    j = client.get("/api/journey", headers=hg).json()
    assert [s["key"] for s in j["steps"]] == ["profile", "find", "save", "apply", "outreach", "track"]
    assert all(s["done"] is False for s in j["steps"])
    assert j["next"] == "profile" and j["completed"] == 0

    client.put("/api/settings/career-profile", headers=hg,
               json={"target_roles": ["Nurse"], "skills": ["patient care"], "remote_pref": "any"})

    def seed():
        conn = db.init_db()
        try:
            pid = db.insert_post(conn, {"content": "Hiring a nurse", "post_url": "https://ex.test/1", "is_hiring": True})
            conn.execute("INSERT INTO applications (post_id, platform, job_url, status) VALUES (?, 'web', 'https://ex.test/1', 'applied')", (pid,))
            conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at) VALUES ('hr@ex.test', 'sent', datetime('now'))")
            conn.commit()
        finally:
            conn.close()
    _as(guest["id"], seed)
    j = client.get("/api/journey", headers=hg).json()
    done = {s["key"]: s["done"] for s in j["steps"]}
    assert done == {"profile": True, "find": True, "save": True, "apply": True, "outreach": True, "track": False}
    assert j["next"] == "track"

    def advance():
        conn = db.init_db()
        try:
            conn.execute("INSERT INTO pipeline_leads (recipient_email, stage) VALUES ('hr@ex.test', 'interviewing')")
            conn.commit()
        finally:
            conn.close()
    _as(guest["id"], advance)
    j = client.get("/api/journey", headers=hg).json()
    assert j["next"] is None and j["completed"] == 6


def test_journey_is_per_user(client, owner_and_guest):
    ho, owner, hg, _ = owner_and_guest

    def seed():
        conn = db.init_db()
        try:
            db.insert_post(conn, {"content": "Owner post", "post_url": "https://ex.test/o", "is_hiring": True})
        finally:
            conn.close()
    _as(owner["id"], seed)
    find = lambda h: {s["key"]: s["done"] for s in client.get("/api/journey", headers=h).json()["steps"]}["find"]
    assert find(ho) is True
    assert find(hg) is False


# ─── 4. Resume suggestions without AI ───────────────────────────────────────

RESUME = ("Jane Doe — Senior Data Analyst, Manchester, UK. 6+ years experience.\n"
          "Skills: Python, SQL, SQL, Tableau, Excel, stakeholder management.\n"
          "Data Analyst at Acme 2018-2024. Open to remote.")


def test_suggest_without_ai_key_uses_heuristics(client, owner_and_guest):
    _, _, hg, _ = owner_and_guest
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=hg, json={"resume_text": RESUME})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "heuristic" and body["ai_configured"] is False and body["saved"] is False
    s = body["suggestions"]
    assert "Senior Data Analyst" in s["target_roles"]
    assert {"python", "sql", "tableau"} <= set(s["skills"])
    assert "Manchester" in s["locations"] and s["years_experience"] == 6


def _write_text_pdf(path, text):
    """Minimal single-page PDF with real extractable text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs pdftotext (or pypdf)")
def test_suggest_from_uploaded_text_pdf_without_ai(client, owner_and_guest, tmp_path):
    _, _, hg, _ = owner_and_guest
    pdf = tmp_path / "cv.pdf"
    _write_text_pdf(pdf, "Registered Nurse in London with 5 years of patient care")
    with pdf.open("rb") as f:
        up = client.post("/api/settings/upload-resume", headers=hg, files={"file": ("cv.pdf", f, "application/pdf")})
    assert up.status_code == 200, up.text
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=hg, json={})
    assert r.status_code == 200, r.text
    s = r.json()["suggestions"]
    assert "Registered Nurse" in s["target_roles"] and "London" in s["locations"]


def test_suggest_error_codes(client, owner_and_guest, tmp_path):
    _, _, hg, guest = owner_and_guest
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=hg, json={})
    assert r.status_code == 400 and r.json()["code"] == "resume_missing"

    bad = tmp_path / "scan.pdf"
    bad.write_bytes(b"%PDF-1.4 not really a pdf")
    _as(guest["id"], us.save_profile, {"resume_path": str(bad)})
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=hg, json={})
    assert r.status_code == 400 and r.json()["code"] == "resume_unreadable"

    # Readable but nothing recognisable, and no AI key → ai_not_configured.
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=hg,
                    json={"resume_text": "lorem ipsum dolor sit amet"})
    assert r.status_code == 400
    assert r.json()["code"] == "ai_not_configured" and "Settings › AI models" in r.json()["message"]


def test_suggest_llm_failure_falls_back_or_reports(owner_and_guest):
    from services import career_profile as svc
    _, _, _, guest = owner_and_guest

    def boom(*a, **k):
        raise RuntimeError("401 bad key")
    out = _as(guest["id"], svc.suggest_from_resume, RESUME, llm=boom)
    assert out["status"] == "ok" and out["method"] == "heuristic" and "401" in out["notice"]
    out = _as(guest["id"], svc.suggest_from_resume, "lorem ipsum", llm=boom)
    assert out["code"] == "ai_provider_error"
    out = _as(guest["id"], svc.suggest_from_resume, RESUME, llm=lambda *a, **k: "nope")
    assert out["code"] == "ai_bad_response"


# ─── 5. SPA fallback ────────────────────────────────────────────────────────

def test_spa_fallback_serves_index_for_deep_links(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from spa_static import SPAStaticFiles

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>SPA</html>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}
    app.mount("/", SPAStaticFiles(directory=str(tmp_path), html=True))
    c = TestClient(app)
    for path in ("/", "/register", "/pipeline", "/lead/42", "/settings/"):
        r = c.get(path)
        assert r.status_code == 200 and "SPA" in r.text, path
    assert c.get("/assets/app.js").text == "console.log(1)"
    assert c.get("/assets/missing.js").status_code == 404
    assert c.get("/api/nope").status_code == 404
    assert c.get("/api/ping").json() == {"ok": True}
    assert c.post("/register").status_code in (404, 405)


def test_server_deep_link_returns_index(client):
    from pathlib import Path
    if not (Path("frontend") / "index.html").exists():
        pytest.skip("frontend/ not built")
    r = client.get("/register")
    assert r.status_code == 200 and "<html" in r.text.lower()
    assert client.get("/api/definitely-not-a-route").status_code in (401, 404)


# ─── 6. Search defaults to the career profile ───────────────────────────────

def test_search_defaults_from_career_profile(client, owner_and_guest, monkeypatch):
    _, _, hg, _ = owner_and_guest
    import routes.jobs as rj
    calls = []
    from services import job_search
    li_calls = []
    monkeypatch.setattr(rj, "scrape_linkedin", lambda k, l, n: li_calls.append((k, l)) or [])
    # Browser-free providers receive the (defaulted) keywords/location; no network here.
    monkeypatch.setattr(job_search, "search",
                        lambda k, l, **kw: calls.append((k, l)) or {"jobs": [], "providers": []})

    r = client.post("/api/search", headers=hg, json={"keywords": "", "location": ""})
    assert r.status_code == 400 and r.json()["profile_complete"] is False

    client.put("/api/settings/career-profile", headers=hg,
               json={"target_roles": ["HR Generalist"], "locations": ["Leeds"], "skills": ["payroll"]})
    r = client.post("/api/search", headers=hg, json={"keywords": "", "location": "", "platforms": ["linkedin"]})
    body = r.json()
    assert body["defaulted_from_profile"] is True and set(body["defaulted_fields"]) == {"keywords", "location"}
    assert calls[-1] == ("HR Generalist", "Leeds")

    r = client.post("/api/search", headers=hg, json={"keywords": "Payroll Officer", "location": "York",
                                                      "platforms": ["linkedin"]})
    assert r.json()["defaulted_from_profile"] is False and calls[-1] == ("Payroll Officer", "York")
    assert li_calls == []  # guest never drives the owner's LinkedIn
