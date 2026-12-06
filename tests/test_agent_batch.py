"""Batched AI work and the expanded Agent Hub (squads, research, batch outreach)."""
import json

import pytest

import db
from services import agent_hub as ah


@pytest.fixture
def as_user(tmp_data):
    tok = db.current_user_id.set(42)
    yield 42
    db.current_user_id.reset(tok)


def _batch_llm(n_calls):
    def llm(prompt, **kw):
        n_calls.append(prompt)
        ids = sorted(set(__import__("re").findall(r"### INPUT id=(e\d+)", prompt)))
        return json.dumps([{"id": i, "subject": f"Subject {i}", "body": f"Hello, this is the email for {i}. " * 3}
                           for i in ids])
    return llm


def test_generate_emails_batch_one_call_many_emails(as_user):
    from services.email_service import generate_emails_batch
    calls = []
    posts = [{"content": f"We are hiring ML engineers at Co{i}. " * 3, "is_hiring": True} for i in range(5)]
    out = generate_emails_batch(posts, llm=_batch_llm(calls))
    assert len(calls) == 1
    assert [o["subject"] for o in out] == [f"Subject e{i}" for i in range(1, 6)]


def test_generate_emails_batch_marks_missing_items(as_user):
    from services.email_service import generate_emails_batch
    llm = lambda p, **k: json.dumps([{"id": "e2", "subject": "S", "body": "B" * 80}])
    out = generate_emails_batch([{"content": "x" * 60}, {"content": "y" * 60}], llm=llm)
    assert out[0].get("error") and out[1]["subject"] == "S"


def test_prefetch_caches_and_personalized_email_uses_cache(as_user):
    from services import auto_apply as aa
    calls = []
    jobs = [{"post_url": f"https://x/{i}", "content": "Hiring an AI engineer now. " * 4, "role": "AI", "company": f"C{i}"}
            for i in range(3)]
    assert aa.prefetch_emails(jobs, llm=_batch_llm(calls)) == 3
    assert len(calls) == 1
    subject, body = aa._generate_personalized_email(jobs[1])
    assert subject == "Subject e2"
    assert aa.prefetch_emails(jobs[:1], llm=_batch_llm(calls)) == 0  # <2 uncached → no call


def test_batch_outreach_agent_reviews_into_drafts_never_sends(as_user, monkeypatch):
    import services.email_service as es
    conn = db.init_db()
    for i in range(3):
        conn.execute("INSERT INTO posts (post_url, content_hash, content, email, is_hiring, domain_relevance) VALUES (?,?,?,?,1,'High')",
                     (f"https://p/{i}", f"h{i}", "We are hiring an ML engineer. " * 3, f"hr{i}@co{i}.example"))
    conn.commit(); conn.close()
    monkeypatch.setattr(es, "is_email_blocked", lambda *a, **k: False)
    sent = []
    monkeypatch.setattr(es, "send_email", lambda *a, **k: sent.append(a))
    calls = []
    rid = ah.create_run("outreach_batch", {"count": "3"}, runner="builtin", start=False)["run"]["id"]
    run = ah.execute_run(rid, llm=_batch_llm(calls))
    assert run["status"] == "needs_review", run.get("error")
    assert len(run["output"]["emails"]) == 3 and len(calls) == 1
    ok = ah.review_run(rid, "approved")
    assert ok["status"] == "ok" and len(ok["run"]["output"]["draft_outreach_ids"]) == 3
    assert sent == []


def test_outreach_batch_count_validated(as_user):
    assert ah.create_run("outreach_batch", {"count": "99"}, runner="builtin", start=False)["status"] == "error"


def test_squad_spawns_all_agents(as_user):
    res = ah.spawn_squad("market_research", {"role": "FDE"}, runner="builtin")
    assert res["status"] == "ok"
    assert [r["agent"] for r in res["runs"]] == ah.SQUADS["market_research"]["agents"]
    assert ah.spawn_squad("nope")["status"] == "error"


def test_web_agent_lets_cli_search_the_web(as_user, monkeypatch):
    from services import agent_connectors as ac
    seen = {}

    def fake_run_prompt(runner, prompt, system="", llm=None, web=False, **k):
        seen.update(runner=runner, web=web, prompt=prompt)
        return {"status": "ok", "output": "report", "runner": runner}
    monkeypatch.setattr(ac, "run_prompt", fake_run_prompt)
    res = ah._execute_agent("salary_benchmark", {"role": "FDE", "location": "Bengaluru"}, "claude")
    assert res["status"] == "ok" and seen["web"] is True and "FDE" in seen["prompt"]


def test_pipeline_strategist_uses_own_numbers(as_user):
    got = {}
    llm = lambda prompt, **k: got.setdefault("p", prompt) or "advice"
    res = ah._execute_agent("pipeline_strategist", {}, "builtin", llm=llm)
    assert res["status"] == "ok" and "NUMBERS" in got["p"]
