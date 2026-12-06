"""Naukri reader agent: rules/AI judging and engine integration."""
import json

import pytest

import db
from services import naukri_reader as nr

CP = {"years_experience": 3, "skills": {"python": 5, "rag": 5, "fastapi": 4, "llm": 5, "pytorch": 4}}


def test_required_years():
    assert nr.required_years("Experience: 8-12 Yrs") == 8
    assert nr.required_years("minimum 5 years of experience") == 5
    assert nr.required_years("3+ years") == 3
    assert nr.required_years("no number") is None


def test_rules_judge_rejects_seniority_and_wrong_stack():
    assert not nr.rules_judge({"content": "Experience: 8-12 Yrs"}, "Python RAG FastAPI LLM", CP)["apply"]
    v = nr.rules_judge({"content": "Experience: 2-5 Yrs"}, "SAP ABAP HANA AMDP", CP)
    assert not v["apply"] and "only 0" in v["reason"]
    assert nr.rules_judge({"content": "2-5 Yrs"}, "Python, RAG, LLM agents with FastAPI", CP)["apply"]


@pytest.fixture
def user(tmp_data, monkeypatch):
    tok = db.current_user_id.set(9)
    import user_settings as us
    monkeypatch.setattr(us, "get_career_profile", lambda: CP)
    monkeypatch.setattr(us, "get_career_prompt_context", lambda: "3 yrs AI engineer")
    yield
    db.current_user_id.reset(tok)


def test_judge_jobs_one_call_and_hard_years_rule_wins(user):
    calls = []

    def llm(prompt, **k):
        calls.append(prompt)
        return json.dumps([{"id": "j1", "apply": True, "fit": 8, "reason": "LLM platform role"},
                           {"id": "j2", "apply": True, "fit": 9, "reason": "model says yes"}])
    items = [{"job": {"role": "AI Engineer", "content": "2-5 Yrs"}, "jd": "Python RAG"},
             {"job": {"role": "Principal AI", "content": "Experience: 12-15 Yrs"}, "jd": "Python RAG LLM"}]
    v = nr.judge_jobs(items, llm=llm)
    assert len(calls) == 1
    assert v[0]["apply"] and v[0]["by"] == "ai"
    assert not v[1]["apply"] and v[1]["by"] == "rules"   # 12 yrs vs 3: AI can't override


def test_judge_falls_back_to_rules_when_ai_fails(user):
    def boom(*a, **k):
        raise RuntimeError("engine down")
    v = nr.judge_jobs([{"job": {"content": "2-5 Yrs"}, "jd": "Python RAG LLM FastAPI"}], llm=boom)
    assert v[0]["by"] == "rules" and v[0]["apply"]


def test_engine_uses_verdicts_without_visiting_site(user):
    from services import auto_apply as aa
    eng = aa.AutoApplyEngine.__new__(aa.AutoApplyEngine)
    eng._naukri_verdicts = {
        "https://www.naukri.com/a": {"kind": "direct", "apply": False, "fit": 2, "reason": "SAP role"},
        "https://www.naukri.com/b": {"kind": "external"},
    }
    import browser_guard
    browser_guard_allowed = browser_guard.browser_allowed
    try:
        browser_guard.browser_allowed = lambda: True
        r = eng._naukri_apply({"post_url": "https://www.naukri.com/a"})
        assert r["status"] == "skipped" and r["reason"] == "not_fit" and "SAP" in r["error"]
        r = eng._naukri_apply({"post_url": "https://www.naukri.com/b"})
        assert r["reason"] == "external" and not r["retry"]
    finally:
        browser_guard.browser_allowed = browser_guard_allowed
