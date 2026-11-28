"""Per-user career profile: neutral defaults, HR-relevant scoring, owner unchanged.

Run: pytest tests/test_career_profile.py -v
"""

import json

import pytest

import db
import user_settings as us

HR_PROFILE = {
    "target_roles": ["HR Business Partner", "HR Generalist", "Talent Acquisition Specialist"],
    "seniority": "mid",
    "years_experience": 5,
    "skills": {"recruiting": 5, "onboarding": 4, "employee relations": 5, "payroll": 3,
               "hris": 3, "performance management": 4, "labor law": 3},
    "domains": ["retail"],
    "domain_keywords": ["retail", "store", "e-commerce"],
    "locations": ["Manchester"],
    "remote_pref": "hybrid",
    "min_salary": 40000,
    "salary_currency": "GBP",
    "excluded_companies": ["Acme Retail Ltd"],
    "job_types": ["full_time"],
    "languages": ["English"],
    "headline": "HR Generalist, 5 years in retail",
}

HR_JOB = dict(
    role="HR Business Partner",
    content=("We are hiring an HR Business Partner for our retail stores in Manchester. "
             "You will own recruiting, onboarding, employee relations and performance "
             "management across 20 stores. HRIS experience (Workday) and UK labor law "
             "knowledge required. 3-6 years experience. Hybrid."),
    location="Manchester (Hybrid)", experience="3-6 years",
)
ML_JOB = dict(
    role="Machine Learning Engineer",
    content=("Join our healthcare AI team building clinical NLP models with PyTorch, "
             "LLM fine-tuning, RAG pipelines and MLOps on Kubernetes. Python, FastAPI, "
             "Docker required. 2-4 years experience. Remote."),
    location="Remote", experience="2-4 years",
)


@pytest.fixture(autouse=True)
def isolated(tmp_data, monkeypatch):
    monkeypatch.delenv("COOLKIT_SECRET_KEY", raising=False)
    monkeypatch.setattr(us, "SECRET_KEY_PATH", tmp_data / ".secret_key")
    monkeypatch.setattr(us, "_fernet", None)
    us._invalidate_career_cache()
    yield
    us._invalidate_career_cache()


@pytest.fixture
def as_user():
    """Context manager-ish helper: run code as a given user id."""
    tokens = []

    def _set(uid):
        tokens.append(db.current_user_id.set(uid))
        us._invalidate_career_cache()
    yield _set
    for t in reversed(tokens):
        db.current_user_id.reset(t)
    us._invalidate_career_cache()


def _no_owner(monkeypatch):
    monkeypatch.setenv("COOLKIT_LEGACY_USER_ID", "no-legacy-owner")


# ─── API ────────────────────────────────────────────────────────────────────

def test_new_user_gets_empty_profile_and_needs_setup(make_user, client, monkeypatch):
    _no_owner(monkeypatch)
    h, _ = make_user("empty@example.com")
    r = client.get("/api/settings/career-profile", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["profile_complete"] is False
    assert set(body["missing"]) == {"target_roles", "skills", "locations_or_remote"}
    cp = body["career_profile"]
    assert cp["target_roles"] == [] and cp["skills"] == {} and cp["domains"] == []
    assert cp["source"] == "empty"
    # No owner bias leaks into a new user's legacy search config either.
    sc = client.get("/api/settings/search-config", headers=h).json()
    assert sc["target_roles"] == [] and sc["resume_skills"] == {} and sc["domain_keywords"] == []
    blob = json.dumps(body).lower() + json.dumps(sc).lower()
    for word in ("healthcare", "clinical", "oncology", "ai engineer"):
        assert word not in blob
    assert client.get("/api/settings/all", headers=h).json()["career_profile_status"]["profile_complete"] is False


def test_put_validates_and_is_isolated(make_user, client, monkeypatch):
    _no_owner(monkeypatch)
    ha, _ = make_user("hr-a@example.com")
    hb, _ = make_user("hr-b@example.com")

    bad = client.put("/api/settings/career-profile", headers=ha,
                     json={"seniority": "wizard", "skills": {"x": 9}, "remote_pref": "moon",
                           "salary_currency": "dollars", "bogus": 1})
    assert bad.status_code == 400
    errs = " ".join(bad.json()["errors"])
    for f in ("seniority", "skills.x", "remote_pref", "salary_currency", "unknown fields"):
        assert f in errs

    ok = client.put("/api/settings/career-profile", headers=ha, json=HR_PROFILE)
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["profile_complete"] is True and body["missing"] == []
    assert body["career_profile"]["target_roles"] == HR_PROFILE["target_roles"]
    assert body["career_profile"]["source"] == "user"

    # Partial update keeps other fields.
    r = client.put("/api/settings/career-profile", headers=ha, json={"languages": ["English", "Polish"]})
    assert r.json()["career_profile"]["skills"]["recruiting"] == 5

    # User B sees none of it.
    b = client.get("/api/settings/career-profile", headers=hb).json()
    assert b["career_profile"]["target_roles"] == [] and b["profile_complete"] is False


def test_suggest_from_resume_mocked_llm(make_user, client, monkeypatch, as_user):
    _no_owner(monkeypatch)
    from services import career_profile as svc
    h, user = make_user("suggest@example.com")
    as_user(user["id"])

    fake = json.dumps({"target_roles": ["Registered Nurse"], "skills": {"patient care": 5, "triage": 9},
                       "years_experience": 4, "seniority": "mid", "domains": ["hospital care"],
                       "current_employer": "St Mary's", "headline": "RN"})
    out = svc.suggest_from_resume("RESUME TEXT ...", llm=lambda *a, **k: fake)
    assert out["status"] == "ok" and out["saved"] is False
    s = out["suggestions"]
    assert s["target_roles"] == ["Registered Nurse"]
    assert "skills" not in s  # invalid weight (9) → whole field dropped, reported
    assert any("triage" in e for e in out["dropped"])
    assert s["excluded_companies"] == ["St Mary's"]
    # Nothing was persisted.
    assert us.get_career_profile()["target_roles"] == []

    bad = svc.suggest_from_resume("x", llm=lambda *a, **k: "not json")
    assert bad["status"] == "error"
    # No resume uploaded and no text → clear 400 from the endpoint.
    r = client.post("/api/settings/career-profile/suggest-from-resume", headers=h, json={})
    assert r.status_code == 400 and "resume" in r.json()["message"].lower()


# ─── Scoring ────────────────────────────────────────────────────────────────

def test_hr_user_scores_hr_job_above_ml_job(make_user, client, monkeypatch, as_user):
    _no_owner(monkeypatch)
    from services.smart_filter import score_job
    from services.ats_scorer import compute_ats_score
    from extractors.fitness import is_good_fit
    from services.search_queries import build_search_queries, job_search_queries

    h, user = make_user("hr@example.com")
    assert client.put("/api/settings/career-profile", headers=h, json=HR_PROFILE).status_code == 200
    as_user(user["id"])

    hr = score_job(**HR_JOB)
    ml = score_job(**ML_JOB)
    assert hr["profile_complete"] is True
    assert hr["smart_score"] > ml["smart_score"], (hr, ml)
    assert hr["verdict"] == "APPLY"
    assert hr["breakdown"]["role_match"]["score"] == 10.0
    assert ml["breakdown"]["role_match"]["score"] <= 3.0
    assert "healthcare" not in json.dumps(hr).lower()

    ats_hr = compute_ats_score(HR_JOB["content"])
    ats_ml = compute_ats_score(ML_JOB["content"])
    assert ats_hr["ats_score"] > ats_ml["ats_score"]
    assert "recruiting" in ats_hr["matched"]

    assert is_good_fit("HR Business Partner", "3-5 years")[0] is True
    assert is_good_fit("Machine Learning Engineer", "2 years")[0] is False

    qs = build_search_queries()
    assert qs and all("healthcare" not in q.lower() and "ai engineer" not in q.lower() for q in qs)
    assert any("HR Business Partner" in q for q in qs)
    assert "HR Business Partner retail" in job_search_queries()


def test_empty_profile_is_unscored(make_user, monkeypatch, as_user):
    _no_owner(monkeypatch)
    from services.smart_filter import score_job
    from services.ats_scorer import compute_ats_score
    from services.quality_gate import gate_check
    from services.search_queries import build_search_queries, hashtag_feeds
    from extractors.text import score_domain_relevance

    _, user = make_user("blank@example.com")
    as_user(user["id"])

    r = score_job(**ML_JOB)
    assert r["smart_score"] is None
    assert r["verdict"] == "NEEDS_SETUP" and r["profile_complete"] is False
    assert "target_roles" in r["missing"]

    a = compute_ats_score(ML_JOB["content"])
    assert a["ats_score"] is None and a["verdict"] == "needs_setup"

    g = gate_check(jd_text=ML_JOB["content"], smart_score=None)
    assert g["tier"] == "needs_setup" and g["should_apply"] is False

    assert build_search_queries() == []
    assert not any("health" in t or "ai" == t for t in hashtag_feeds())
    # No healthcare bias in domain relevance for a blank user.
    assert score_domain_relevance("hospital clinical oncology healthcare patient") == "Low"


def test_excluded_company_blocks_email(make_user, client, monkeypatch, as_user):
    _no_owner(monkeypatch)
    from services.email_service import _is_blocked_email
    h, user = make_user("block@example.com")
    client.put("/api/settings/career-profile", headers=h, json=HR_PROFILE)
    client.post("/api/settings/profile", headers=h, json={"employer": "Northwind", "employer_domain": "northwind.test"})
    as_user(user["id"])
    assert _is_blocked_email("hr@other.test", "Acme Retail Ltd") is True
    assert _is_blocked_email("jane@northwind.test") is True
    assert _is_blocked_email("x@other.test", "Northwind Group") is True
    assert _is_blocked_email("x@other.test", "Contoso") is False


# ─── Legacy owner unchanged ─────────────────────────────────────────────────

def test_owner_falls_back_to_config(monkeypatch):
    """No user context = legacy owner: career profile mirrors config.py globals and
    the original scoring heuristics/query engine are used."""
    import config
    from services.smart_filter import score_job
    from services.search_queries import job_search_queries, hashtag_feeds, linkedin_exp_levels

    assert us.is_legacy_owner()
    cp = us.get_career_profile()
    assert cp["_legacy"] is True
    assert cp["target_roles"] == list(config.TARGET_ROLES)
    assert cp["skills"] == dict(config.RESUME_SKILLS)
    assert cp["domain_keywords"] == list(config.DOMAIN_KEYWORDS)
    assert us.get_role_keywords() == config.ROLE_KEYWORDS
    assert us.public_career_profile(cp)["source"] == "legacy_config"

    assert job_search_queries() == list(config.JOB_SEARCH_QUERIES)
    assert hashtag_feeds() == list(config.HASHTAG_FEEDS)
    assert linkedin_exp_levels() == config.JOB_EXP_LEVELS

    r = score_job(role="Agentic AI Developer", content="python agents", location="Bangalore")
    # Legacy-only ladder + India-first location ladder are preserved for the owner.
    assert r["breakdown"]["role_match"]["reason"] == "agentic AI role"
    assert r["breakdown"]["location_fit"]["reason"] == "India-based"
