"""Apply Studio: evidence matching, claim removal, state persistence, per-user isolation,
and that nothing is submitted without an explicit confirm. LLM and browser are always mocked.

Run: pytest tests/test_apply_studio.py -v
"""

import json

import pytest

import db
from services import apply_studio as svc

SNAPSHOT = {
    "about": "Engineer building clinical data tools.",
    "experience": [{"title": "ML Engineer", "company": "Acme Health", "bullets": [
        "Built FastAPI services for lab results", "Cut report time by 40% with Python pipelines"]}],
    "projects": [{"name": "MedRAG", "description": "Retrieval for clinicians", "skills": ["PyTorch"]}],
    "education": [{"school": "Tech University", "degree": "Master", "field": "AI"}],
    "skills": ["Python", "FastAPI", "PyTorch", "Docker"],
}
PROFILE = {"achievements": ["Published 2 papers"], "projects": [], "skills_summary": ""}
CAREER = {"skills": {"python": 3, "kubernetes": 1}, "years_experience": 3}

JD = ("We need an engineer with Python, FastAPI, Kubernetes and Docker. 5+ years of experience. "
      "Rust is a plus. Master degree preferred.")


@pytest.fixture
def evidence():
    return svc.build_evidence(SNAPSHOT, PROFILE, CAREER)


@pytest.fixture
def conn(tmp_data):
    c = db.init_db(tmp_data / "u.db")
    yield c
    c.close()


def _patch_sources(monkeypatch):
    monkeypatch.setattr(svc, "_load_sources", lambda: (SNAPSHOT, PROFILE, CAREER, True))


# ─── Requirement evidence matching ──────────────────────────────────────────

def test_skill_met_partial_missing(evidence):
    met = svc.match_skill("fastapi", evidence)
    assert met["status"] == "met"
    assert met["evidence"][0]["source"] == "LinkedIn"
    assert "FastAPI" in met["evidence"][0]["quote"]
    # Docker is only in a skills list, never in experience
    assert svc.match_skill("docker", evidence)["status"] == "partial"
    # Kubernetes only in career profile skills -> partial, Rust nowhere -> missing
    assert svc.match_skill("kubernetes", evidence)["status"] == "partial"
    miss = svc.match_skill("rust", evidence)
    assert miss["status"] == "missing" and miss["evidence"] == []


def test_word_boundary_no_false_match(evidence):
    # "go" must not match "good"/"Google" style substrings
    assert svc.match_skill("go", svc.build_evidence({"about": "Good at Google Sheets"}, {}, {}))["status"] == "missing"


def test_match_requirements_years_and_education(evidence):
    cats = {"languages": ["python", "rust"], "frameworks": ["fastapi"], "infra": ["kubernetes", "docker"]}
    reqs = {r["label"]: r for r in svc.match_requirements(JD, evidence, CAREER, cats)}
    assert reqs["python"]["status"] == "met"
    assert reqs["rust"]["status"] == "missing"
    years = reqs["5+ years experience"]
    assert years["status"] == "missing" and "3" in years["note"]
    assert reqs["master"]["status"] == "met"


# ─── Claim removal ──────────────────────────────────────────────────────────

def test_filter_claims_removes_unverifiable(evidence):
    paras = [
        {"text": "I built FastAPI services for lab results. I cut report time by 40%.", "sources": ["E1"]},
        {"text": "I increased revenue by 300%. I have deep Rust expertise. I worked at Google on search.",
         "sources": ["E1"]},
        {"text": "I led a team of engineers.", "sources": []},
        {"text": "Your mission to improve care at Northwind resonates with me.", "sources": ["E99"]},
    ]
    kept, removed = svc.filter_claims(paras, evidence, {"rust", "fastapi", "python"}, company="Northwind")
    text = " ".join(p["text"] for p in kept)
    assert "40%" in text and "FastAPI" in text
    assert "Northwind" in text
    reasons = {r["text"]: r["reason"] for r in removed}
    assert any("300" in r for r in reasons.values())
    assert any("Rust" in t and "Skill" in r for t, r in reasons.items())
    assert any("Google" in r for r in reasons.values())
    assert any("No source" in r for r in reasons.values())
    # unknown source ids are dropped, known ones become chips with labels
    assert kept[0]["sources"][0]["label"].startswith("Experience")
    assert all(s["id"] != "E99" for p in kept for s in p["sources"])


def test_cover_letter_uses_mock_llm_and_strips_claims(conn, monkeypatch):
    _patch_sources(monkeypatch)
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/1", title="ML Engineer", company="Northwind",
                                 jd_text=JD)["lead_id"]
    seen = {}

    def fake_llm(prompt, system, max_tokens, temperature):
        seen["prompt"] = prompt
        return json.dumps({"paragraphs": [
            {"text": "I built FastAPI services for lab results.", "sources": ["E1"]},
            {"text": "I scaled systems to 10 million users.", "sources": ["E1"]}]})

    res = svc.draft_cover_letter(conn, lead_id, tone="warm", llm=fake_llm)
    assert res["status"] == "ok"
    assert "[E1]" in seen["prompt"] and "Tone: warm" in seen["prompt"]
    assert len(res["cover"]["paragraphs"]) == 1
    assert res["cover"]["removed"][0]["text"].startswith("I scaled")
    assert res["cover"]["word_count"] == 7
    # persisted
    assert svc.get_studio(conn, lead_id)["state"]["cover"]["tone"] == "warm"


def test_cover_letter_bad_json(conn, monkeypatch):
    _patch_sources(monkeypatch)
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/2", title="X", company="Y")["lead_id"]
    res = svc.draft_cover_letter(conn, lead_id, llm=lambda *a: "not json")
    assert res["status"] == "error" and res["code"] == "llm_parse"


# ─── State persistence ──────────────────────────────────────────────────────

def test_start_from_post_creates_lead_once(conn):
    conn.execute("INSERT INTO posts (id, post_url, content_hash, content, is_hiring) VALUES (7, 'https://x.test/j', 'h', ?, 1)", (JD,))
    conn.execute("INSERT INTO jobs (post_id, role, company) VALUES (7, 'Data Engineer', 'Initech')")
    conn.commit()
    a = svc.start_from_job(conn, post_id=7)
    b = svc.start_from_job(conn, post_id=7)
    assert a["lead_id"] == b["lead_id"] and a["created"] and not b["created"]
    st = svc.get_studio(conn, a["lead_id"])
    assert st["lead"]["company"] == "Initech" and st["jd_text"] == JD and st["studio_status"] == "draft"
    assert svc.start_from_job(conn, post_id=999)["code"] == "not_found"


def test_state_persists_and_validates(conn):
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/3", title="R", company="C")["lead_id"]
    assert svc.save_state(conn, lead_id, {"step": "cover", "state": {"kit": {"portfolio": "https://me.dev"}}})["status"] == "ok"
    svc.save_state(conn, lead_id, {"state": {"kit": {"referral_done": True}, "bogus": 1}})
    st = svc.get_studio(conn, lead_id)
    assert st["step"] == "cover"
    assert st["state"]["kit"] == {"portfolio": "https://me.dev", "referral_done": True}
    assert "bogus" not in st["state"]
    assert svc.save_state(conn, lead_id, {"step": "nope"})["status"] == "error"
    assert svc.save_state(conn, 4242, {"step": "match"})["code"] == "not_found"


def test_questions_prefill_and_save_back(conn):
    from services.answer_bank import remember
    remember(conn, [{"question": "Are you authorised to work in the UK?", "answer": "Yes"}])
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/4", title="R", company="C")["lead_id"]
    res = svc.prefill_questions(conn, lead_id, "1. Are you authorised to work in the UK?\n- Notice period?\n")
    assert res["prefilled"] == 1
    assert [q["answer"] for q in res["questions"]] == ["Yes", ""]
    items = res["questions"]
    items[1]["answer"] = "30 days"
    assert svc.save_answers(conn, lead_id, items)["saved"] == 2
    lead2 = svc.start_from_job(conn, url="https://jobs.example.com/5", title="R", company="D")["lead_id"]
    assert svc.prefill_questions(conn, lead2, "Notice period?")["questions"][0]["answer"] == "30 days"
    kit = {k["key"]: k for k in svc.get_studio(conn, lead_id)["kit"]}
    assert kit["questions"]["label"] == "Questions 2/2" and kit["questions"]["done"]


# ─── Submit only on explicit confirm ────────────────────────────────────────

def test_no_submit_without_confirm(conn):
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/6", title="R", company="C")["lead_id"]
    for c in (False, None, "true", 1):
        res = svc.submit(conn, lead_id, confirm=c)
        assert res["code"] == "confirmation_required"
    assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
    assert svc.get_studio(conn, lead_id)["studio_status"] == "draft"

    ok = svc.submit(conn, lead_id, confirm=True)
    assert ok["status"] == "ok" and ok["apply_url"] == "https://jobs.example.com/6"
    assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1
    ev = conn.execute("SELECT event_type FROM pipeline_events WHERE lead_id = ?", (lead_id,)).fetchall()
    assert "applied" in [e[0] for e in ev]
    assert svc.get_studio(conn, lead_id)["studio_status"] == "applied"
    assert svc.submit(conn, lead_id, confirm=True)["code"] == "already_applied"


def test_easy_apply_requires_linkedin_url(conn):
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/7", title="R", company="C")["lead_id"]
    assert svc.submit(conn, lead_id, confirm=True, method="easy_apply")["code"] == "not_easy_apply"


def test_submit_route_requires_literal_true(make_user, client):
    h, _ = make_user("sub@example.com")
    lead_id = client.post("/api/studio/start", json={"url": "https://jobs.example.com/8", "title": "R", "company": "C"},
                          headers=h).json()["lead_id"]
    r = client.post(f"/api/studio/{lead_id}/submit", json={"confirm": "true"}, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "confirmation_required"
    r = client.post(f"/api/studio/{lead_id}/submit", json={}, headers=h)
    assert r.status_code == 400
    assert client.get(f"/api/studio/{lead_id}", headers=h).json()["studio_status"] == "draft"


# ─── Per-user isolation ─────────────────────────────────────────────────────

def test_per_user_isolation(make_user, client):
    ha, _ = make_user("a-studio@example.com")
    hb, _ = make_user("b-studio@example.com")
    r = client.post("/api/studio/start", json={"url": "https://jobs.example.com/a", "title": "Secret role",
                                                "company": "A Corp", "jd_text": "private jd"}, headers=ha)
    assert r.status_code == 200, r.text
    lead_id = r.json()["lead_id"]
    assert client.put(f"/api/studio/{lead_id}", json={"step": "resume"}, headers=ha).status_code == 200

    # User B can't see, edit or submit A's application
    assert client.get(f"/api/studio/{lead_id}", headers=hb).status_code == 404
    assert client.put(f"/api/studio/{lead_id}", json={"step": "review"}, headers=hb).status_code == 404
    assert client.post(f"/api/studio/{lead_id}/submit", json={"confirm": True}, headers=hb).status_code == 404
    # A's data is unchanged
    a = client.get(f"/api/studio/{lead_id}", headers=ha).json()
    assert a["step"] == "resume" and a["jd_text"] == "private jd" and a["studio_status"] == "draft"
    assert client.get(f"/api/studio/{lead_id}", headers=hb).status_code == 404
    assert client.get("/api/studio/1").status_code == 401


def test_analyze_match_scores_and_after_resume(conn, monkeypatch):
    _patch_sources(monkeypatch)
    lead_id = svc.start_from_job(conn, url="https://jobs.example.com/9", title="ML Engineer", company="C",
                                 jd_text=JD)["lead_id"]
    m = svc.analyze_match(conn, lead_id)
    assert m["status"] == "ok" and m["has_jd"] and m["score_after"] is None
    assert sum(m["summary"].values()) == len(m["requirements"]) > 0
    svc.save_state(conn, lead_id, {"state": {"resume": {"latex": r"\section{Skills} Python, FastAPI, Docker"}}})
    assert isinstance(svc.analyze_match(conn, lead_id)["score_after"], (int, float))


def test_match_route_without_snapshot(make_user, client):
    h, _ = make_user("m@example.com")
    lead_id = client.post("/api/studio/start", json={"url": "https://jobs.example.com/m", "title": "R", "company": "C"},
                          headers=h).json()["lead_id"]
    r = client.get(f"/api/studio/{lead_id}/match", headers=h)
    assert r.status_code == 200 and r.json()["has_jd"] is False and r.json()["has_snapshot"] is False
