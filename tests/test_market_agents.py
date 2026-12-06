"""Market Intel + Agent Hub: CLI detection, runner commands (no shell), Obscura test
connection errors, coverage classification, focus_skills grounding, approvals state
machine and per-user isolation. Subprocess, browser and LLM are always mocked.

Run: pytest tests/test_market_agents.py -v
"""

import json
import subprocess
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import db
from services import agent_connectors as ac
from services import agent_hub as ah
from services import market_intel as mi
from services import resume_builder as rb


@pytest.fixture
def as_user(tmp_data):
    """Run service code as a fresh non-legacy user with their own DB."""
    tok = db.current_user_id.set(42)
    yield 42
    db.current_user_id.reset(tok)


def _which(installed):
    return lambda name: f"/usr/bin/{name}" if name in installed else None


# ─── CLI detection ──────────────────────────────────────────────────────────

def test_detect_clis_reports_installed_and_version():
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        assert kw.get("shell") in (None, False)
        return SimpleNamespace(stdout=f"{cmd[0].rsplit('/', 1)[1]} 1.2.3\n", stderr="", returncode=0)

    out = {c["name"]: c for c in ac.detect_clis(which=_which({"claude", "agy"}), run=fake_run)}
    assert out["claude"]["installed"] and out["claude"]["version"] == "claude 1.2.3"
    assert not out["codex"]["installed"] and out["codex"]["version"] == ""
    assert out["agy"]["installed"] and out["agy"]["verified_invocation"] is False
    assert all(c[0][1] == "--version" for c in calls) and len(calls) == 2


def test_detect_clis_survives_version_timeout():
    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 10)
    out = ac.detect_clis(which=_which({"codex"}), run=boom)
    codex = next(c for c in out if c["name"] == "codex")
    assert codex["installed"] and "failed" in codex["error"]


# ─── Runner command building ────────────────────────────────────────────────

EVIL = 'hi"; rm -rf / ; echo $(whoami) `id` && {prompt}'


def test_claude_and_codex_commands_keep_prompt_as_one_arg():
    w = _which({"claude", "codex"})
    cmd = ac.build_runner_command("claude", EVIL, which=w)
    assert cmd[:3] == ["/usr/bin/claude", "-p", EVIL] and cmd.count(EVIL) == 1
    # Lean mode: no MCP/settings, tools off for plain text work.
    assert "--strict-mcp-config" in cmd and cmd[cmd.index("--tools") + 1] == ""
    web = ac.build_runner_command("claude", EVIL, which=w, web=True)
    assert web[web.index("--tools") + 1] == "WebSearch,WebFetch" and "--allowedTools" in web
    assert ac.build_runner_command("codex", EVIL, which=w) == ["/usr/bin/codex", "exec", "--skip-git-repo-check", EVIL]
    assert ac.build_runner_command("codex", EVIL, which=w, web=True)[-2:] == ["--search", EVIL]


def test_agy_template_substitutes_within_single_token():
    w = _which({"agy"})
    assert ac.build_runner_command("agy", EVIL, "agy {prompt}", which=w) == ["/usr/bin/agy", EVIL]
    cmd = ac.build_runner_command("agy", EVIL, "agy run --prompt={prompt} --quiet", which=w)
    assert cmd == ["/usr/bin/agy", "run", f"--prompt={EVIL}", "--quiet"]


@pytest.mark.parametrize("tpl", ["bash -c {prompt}", "rm -rf / {prompt}", "agy", "agy --x", "agy 'unclosed {prompt}",
                                 "/bin/sh {prompt}"])
def test_agy_template_rejects_other_binaries_and_bad_templates(tpl):
    with pytest.raises(ValueError):
        ac.build_runner_command("agy", "x", tpl, which=_which({"agy"}))


def test_build_command_rejects_unknown_runner_missing_cli_and_nul():
    with pytest.raises(ValueError):
        ac.build_runner_command("bash", "x", which=_which({"bash"}))
    with pytest.raises(FileNotFoundError):
        ac.build_runner_command("codex", "x", which=_which(set()))
    with pytest.raises(ValueError):
        ac.build_runner_command("claude", "a\x00b", which=_which({"claude"}))


def test_run_cli_uses_argv_no_shell_timeout_and_parses_claude_json(tmp_data):
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return SimpleNamespace(returncode=0, stderr="",
                               stdout=json.dumps({"result": "hello", "total_cost_usd": 0.0123}))

    res = ac.run_cli("claude", EVIL, run=fake_run, which=_which({"claude"}))
    assert res["status"] == "ok" and res["output"] == "hello" and res["cost_usd"] == pytest.approx(0.0123)
    assert isinstance(seen["cmd"], list) and seen["shell"] is False and seen["timeout"] == ac.CLI_TIMEOUT_S
    assert seen["stdin"] is subprocess.DEVNULL and seen["cmd"][2] == EVIL
    assert "<prompt>" in res["command"] and EVIL not in res["command"]


def test_run_cli_timeout_and_disabled_for_non_owner(tmp_data, monkeypatch):
    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    assert "timed out" in ac.run_cli("codex", "x", run=slow, which=_which({"codex"}))["message"]

    tok = db.current_user_id.set(99)
    try:
        monkeypatch.delenv("COOLKIT_CLI_RUNNERS", raising=False)
        res = ac.run_cli("codex", "x", run=lambda *a, **k: pytest.fail("must not run"), which=_which({"codex"}))
        assert res["status"] == "error" and "disabled" in res["message"]
    finally:
        db.current_user_id.reset(tok)


def test_run_prompt_falls_back_to_builtin(tmp_data):
    def fail(cmd, **kw):
        return SimpleNamespace(returncode=1, stdout="", stderr="not logged in")
    res = ac.run_prompt("claude", "q", llm=lambda *a, **k: "builtin answer", run=fail, which=_which({"claude"}))
    assert res["status"] == "ok" and res["runner"] == "builtin" and "not logged in" in res["fallback_reason"]


# ─── Obscura / browser provider ─────────────────────────────────────────────

class _FakePW:
    """Minimal sync_playwright stand-in. connect_error simulates connect failures."""
    def __init__(self, connect_error=None, title="Example Domain"):
        self.connect_error, self.title, self.connected = connect_error, title, None

    def __call__(self):
        return self

    def __enter__(self):
        outer = self

        class Page:
            def goto(self, url, timeout=None):
                outer.visited = url

            def title(self):
                return outer.title

        class Ctx:
            def new_page(self):
                return Page()

            def close(self):
                pass

        class Browser:
            def new_context(self):
                return Ctx()

            def close(self):
                pass

        class Chromium:
            def connect_over_cdp(self, url, timeout=None, **kw):
                outer.connected = (url, kw.get("headers"))
                outer.connect_kwargs = kw
                if outer.connect_error:
                    raise outer.connect_error
                return Browser()

            def launch(self, headless=True):
                outer.connected = ("local", None)
                return Browser()

        return SimpleNamespace(chromium=Chromium())

    def __exit__(self, *a):
        return False


def test_obscura_test_connection_success_sends_token(as_user):
    pw = _FakePW()
    res = ac.test_browser_connection("obscura", "ws://127.0.0.1:9222", "tok123", sync_playwright=pw)
    assert res["status"] == "ok" and res["title"] == "Example Domain"
    assert pw.connected == ("ws://127.0.0.1:9222", {"Authorization": "Bearer tok123"})
    assert pw.visited == "https://example.com"


def test_obscura_without_token_omits_headers_kwarg(as_user):
    # Real Playwright 1.58 rejects headers={} ("expected array, got object").
    pw = _FakePW()
    assert ac.test_browser_connection("obscura", "ws://127.0.0.1:9222", "", sync_playwright=pw)["status"] == "ok"
    assert pw.connect_kwargs == {}


@pytest.mark.parametrize("err,needle", [
    (Exception("connect ECONNREFUSED 127.0.0.1:9222"), "Connection refused"),
    (Exception("WebSocket error: 401 Unauthorized"), "credentials"),
    (TimeoutError("Timeout 20000ms exceeded"), "Timed out"),
    (RuntimeError("weird"), "Browser error"),
])
def test_obscura_test_connection_errors_are_friendly(as_user, err, needle):
    res = ac.test_browser_connection("obscura", "ws://127.0.0.1:9222", "", sync_playwright=_FakePW(err))
    assert res["status"] == "error" and needle in res["message"]


@pytest.mark.parametrize("url", ["", "file:///etc/passwd", "javascript:alert(1)", "ws://", "notaurl"])
def test_obscura_rejects_bad_urls_without_connecting(as_user, url):
    pw = _FakePW()
    res = ac.test_browser_connection("obscura", url, "", sync_playwright=pw)
    assert res["status"] == "error" and pw.connected is None


def test_default_provider_never_uses_linkedin_browser(as_user, monkeypatch):
    import routes.browser as rbw
    monkeypatch.setattr(rbw, "_browser_cmd_q", None, raising=False)
    pw = _FakePW()
    assert ac.test_browser_connection("playwright", sync_playwright=pw)["status"] == "ok"
    assert pw.connected == ("local", None)


def test_connector_secrets_encrypted_and_masked(as_user):
    import user_settings as us
    res = ac.save_connectors({"browser_provider": "obscura", "obscura_cdp_url": "ws://127.0.0.1:9222",
                              "obscura_api_key": "supersecretkey9999", "default_runner": "codex"})
    assert res["status"] == "ok"
    raw = json.dumps(us.get_setting(ac.SETTINGS_KEY))
    assert "supersecretkey9999" not in raw
    pub = ac.public_connectors()
    assert pub["obscura_api_key_masked"] == "••••9999" and "supersecretkey" not in json.dumps(pub)
    # Sending the masked value back keeps the stored key
    ac.save_connectors({"obscura_api_key": pub["obscura_api_key_masked"]})
    assert ac.obscura_api_key() == "supersecretkey9999"
    assert ac.save_connectors({"agy_template": "sh -c {prompt}"})["status"] == "error"
    assert ac.save_connectors({"default_runner": "bash"})["status"] == "error"


# ─── Market stats & coverage ────────────────────────────────────────────────

NOW = datetime(2026, 11, 28, 12, 0, 0)


def _add_job(conn, role, content, days_ago, experience=""):
    ts = (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute("INSERT INTO posts (content_hash, content, is_hiring) VALUES (?, ?, 1)",
                       (f"h{role}{content}{days_ago}{id(object())}", content))
    conn.execute("INSERT INTO jobs (post_id, role, company, experience, created_at) VALUES (?, ?, 'Co', ?, ?)",
                 (cur.lastrowid, role, experience, ts))


def test_role_market_counts_windows_skills_salary(as_user):
    conn = db.init_db()
    for i in range(3):
        _add_job(conn, "Senior Data Engineer", "Need Python and SQL. Salary $120k - $150k. 5+ years experience", 5)
    _add_job(conn, "Data Engineer", "Python, Kubernetes", 40)
    _add_job(conn, "Marketing Manager", "Python", 3)  # different role
    _add_job(conn, "Data Engineer", "Python", 90)      # outside both windows
    conn.commit()
    res = mi.role_market(conn, "data engineer", now=NOW)
    assert res["demand"] == {"last_30d": 3, "prior_30d": 1, "change_pct": 200.0}
    assert res["low_data"] is True and res["sample_size"] == 3
    skills = {s["skill"]: s["pct"] for s in res["top_skills"]}
    assert skills.get("python") == 100.0 or skills.get("Python") == 100.0
    assert res["salary"][0]["currency"] == "USD" and res["salary"][0]["min"] == 120000
    assert res["seniority"][0]["level"] == "senior"


def test_parse_salary_variants():
    assert mi.parse_salary("£50,000 - £60,000 per year") == ("GBP", 50000, 60000)
    assert mi.parse_salary("CTC 20-30 LPA") == ("INR", 2000000, 3000000)
    assert mi.parse_salary("$25 - $40 per hour") is None
    assert mi.parse_salary("no money talk") is None


def test_role_market_validates_input(as_user):
    conn = db.init_db()
    assert mi.role_market(conn, "")["status"] == "error"
    assert mi.role_market(conn, "x" * 500)["status"] == "error"


def test_classify_skill_three_states():
    ev = {"resume": "Skills: SQL, Excel", "profile": "Stakeholder management | Tableau", "snapshot": '{"skills": ["Excel"]}'}
    assert mi.classify_skill("SQL", ev)["status"] == "on_resume"
    t = mi.classify_skill("Tableau", ev)
    assert t["status"] == "evidence_not_on_resume" and t["evidence"] == ["profile"]
    assert mi.classify_skill("Power BI", ev)["status"] == "missing"
    # word boundary: "R" must not match inside "Excel"/"SQL"
    assert mi.classify_skill("Go", {"resume": "Good at Google Sheets", "profile": "", "snapshot": ""})["status"] == "missing"
    cov = mi.compute_coverage({"role": "x", "top_skills": [{"skill": "SQL", "pct": 50}, {"skill": "Power BI", "pct": 40}]}, ev)
    assert cov["coverage_pct"] == 50.0 and cov["has_resume"]


# ─── focus_skills grounding ─────────────────────────────────────────────────

SNAP = {"name": "A", "headline": "Analyst", "about": "", "experience": [
    {"title": "Analyst", "company": "Shop", "start": "2022", "end": "Present", "bullets": ["Built Tableau dashboards"]}],
    "education": [], "projects": [], "skills": ["SQL", "Tableau"], "profile_url": ""}


def test_focus_skills_never_adds_unevidenced_skills(as_user, monkeypatch):
    monkeypatch.setattr(rb, "get_latest_snapshot", lambda: {"id": 1, "snapshot": SNAP, "raw_sections": {}})
    prompts = []

    def llm(prompt, system, max_tokens, temperature):
        prompts.append(prompt)
        # A misbehaving model tries to sneak in a skill the user doesn't have
        return json.dumps({"summary": "Analyst.", "experience": [{"id": "E0", "bullets": ["Built Tableau dashboards"]}],
                           "skills": {"Tools": ["Tableau", "SQL", "Snowflake"]}})

    res = rb.generate_resume("Data Analyst", llm=llm, profile={"name": "A"}, focus_skills=["Tableau", "Snowflake", "dbt"])
    assert res["focus_applied"] == ["Tableau"] and res["focus_dropped"] == ["Snowflake", "dbt"]
    focus_line = [l for l in prompts[0].splitlines() if l.startswith("Focus skills")][0]
    assert "Tableau" in focus_line and "Snowflake" not in focus_line and "dbt" not in focus_line
    assert "Snowflake" not in res["latex"] and "dbt" not in res["latex"]
    assert any("Snowflake" in w for w in res["warnings"])


def test_improve_resume_only_focuses_evidence_and_reports_coverage(as_user, monkeypatch):
    conn = db.init_db()
    for _ in range(3):
        _add_job(conn, "Data Analyst", "SQL Tableau Snowflake", 2)
    conn.commit()
    monkeypatch.setattr(mi, "_user_extra_skills", lambda: ["Tableau", "Snowflake"])
    captured = {}

    def fake_generate(role, jd_text="", llm=None, focus_skills=None):
        captured["focus"] = focus_skills
        return {"latex": "\\section{Skills} SQL, Tableau", "warnings": [], "focus_applied": focus_skills,
                "focus_dropped": []}
    monkeypatch.setattr(rb, "generate_resume", fake_generate)
    ev = {"resume": "SQL", "profile": "Tableau", "snapshot": ""}
    res = mi.improve_resume(conn, "Data Analyst", now=NOW, evidence=ev)
    assert res["status"] == "ok"
    assert "Snowflake" not in captured["focus"] and "Tableau" in captured["focus"]
    assert "Snowflake" in res["missing"]
    assert res["coverage_after"] > res["coverage_before"]


def test_learning_plan_filters_to_requested_skills(as_user):
    raw = json.dumps({"plan": [{"skill": "Snowflake", "why": "w", "steps": ["a", "b"], "proof": "p", "est_hours": 20},
                               {"skill": "Rust", "why": "not asked"}]})
    res = mi.learning_plan("Data Analyst", ["Snowflake"], llm=lambda *a, **k: raw)
    assert res["status"] == "ok" and [p["skill"] for p in res["plan"]] == ["Snowflake"]
    assert mi.learning_plan("Data Analyst", ["x"], llm=lambda *a, **k: "nope")["status"] == "error"


def test_web_trends_drops_uncited_items(as_user):
    research = lambda q: {"status": "ok", "provider": "obscura",
                          "pages": [{"url": "https://a.example/x", "title": "A", "text": "dbt is hot"}]}
    raw = json.dumps({"trends": [{"name": "dbt", "summary": "s", "url": "https://a.example/x"},
                                 {"name": "made up", "summary": "s", "url": "https://evil.example"}]})
    res = mi.web_trends("Data Analyst", llm=lambda *a, **k: raw, research=research)
    assert res["source"] == "web" and [t["name"] for t in res["trends"]] == ["dbt"]
    assert res["sources"][0]["url"] == "https://a.example/x"


# ─── Approvals state machine ────────────────────────────────────────────────

def test_outbound_agent_ends_in_review_and_approval_never_sends(as_user, monkeypatch):
    import services.email_service as es
    monkeypatch.setattr(es, "generate_email", lambda d: {"subject": "Hi", "body": "Hello there"})
    sent = []
    monkeypatch.setattr(es, "send_email", lambda *a, **k: sent.append(a))
    res = ah.create_run("email_drafter", {"company": "Co", "role": "Analyst", "recipient_email": "x@co.example"},
                        runner="builtin", start=False)
    rid = res["run"]["id"]
    assert res["run"]["status"] == "queued"
    run = ah.execute_run(rid)
    assert run["status"] == "needs_review" and run["output"]["email"]["body"] == "Hello there"

    bad = ah.review_run(rid, "maybe")
    assert bad["status"] == "error"
    ok = ah.review_run(rid, "approved", {"email": {"to": "x@co.example", "subject": "Edited", "body": "New body"}})
    assert ok["status"] == "ok" and ok["run"]["status"] == "done" and ok["run"]["review_decision"] == "approved"
    assert ok["run"]["output"]["edited"] and ok["run"]["output"]["email"]["subject"] == "Edited"
    conn = db.init_db()
    row = conn.execute("SELECT status, subject FROM email_outreach WHERE id = ?",
                       (ok["run"]["output"]["draft_outreach_id"],)).fetchone()
    assert tuple(row) == ("draft", "Edited")
    assert sent == []
    # Can't review twice
    assert ah.review_run(rid, "rejected")["code"] == 409


def test_reject_and_non_outbound_and_failure_paths(as_user, monkeypatch):
    import services.email_service as es
    monkeypatch.setattr(es, "generate_email", lambda d: {"subject": "Hi", "body": "B"})
    rid = ah.create_run("email_drafter", {"company": "Co", "role": "R"}, runner="builtin", start=False)["run"]["id"]
    ah.execute_run(rid)
    rej = ah.review_run(rid, "rejected")
    assert rej["run"]["status"] == "done" and rej["run"]["review_decision"] == "rejected"
    assert "draft_outreach_id" not in rej["run"]["output"]

    import services.ai_tools as at
    monkeypatch.setattr(at, "interview_prep", lambda c, r: {"rounds": []})
    rid2 = ah.create_run("interview_prep", {"company": "Co", "role": "R"}, runner="builtin", start=False)["run"]["id"]
    assert ah.execute_run(rid2)["status"] == "done"
    assert ah.review_run(rid2, "approved")["code"] == 409

    monkeypatch.setattr(at, "interview_prep", lambda c, r: {"error": "AI down"})
    rid3 = ah.create_run("interview_prep", {"company": "Co", "role": "R"}, runner="builtin", start=False)["run"]["id"]
    run3 = ah.execute_run(rid3)
    assert run3["status"] == "failed" and "AI down" in run3["error"]


def test_create_run_validation(as_user):
    assert ah.create_run("nope", {}, start=False)["status"] == "error"
    assert ah.create_run("interview_prep", {"company": "Co"}, start=False)["status"] == "error"
    assert ah.create_run("interview_prep", {"company": "Co", "role": "R"}, runner="bash", start=False)["status"] == "error"
    assert ah.create_run("followup_writer", {"outreach_id": "1; DROP"}, start=False)["status"] == "error"


# ─── HTTP + isolation ───────────────────────────────────────────────────────

def test_agent_runs_and_connectors_isolated_between_users(client, make_user, monkeypatch):
    monkeypatch.setattr(ah, "execute_run", lambda run_id, llm=None: None)
    ha, _ = make_user("a@example.com")
    hb, _ = make_user("b@example.com")
    r = client.post("/api/agents/runs", json={"agent": "interview_prep", "inputs": {"company": "Co", "role": "R"},
                                             "runner": "builtin"}, headers=ha)
    assert r.status_code == 200, r.text
    rid = r.json()["run"]["id"]
    assert client.get("/api/agents/runs", headers=hb).json()["runs"] == []
    assert client.get(f"/api/agents/runs/{rid}", headers=hb).status_code == 404
    assert len(client.get("/api/agents/runs", headers=ha).json()["runs"]) == 1

    r = client.put("/api/agents/connectors", json={"obscura_cdp_url": "ws://127.0.0.1:9222",
                                                   "obscura_api_key": "abcdefgh12345678"}, headers=ha)
    assert r.status_code == 200 and "abcdefgh" not in r.text
    b = client.get("/api/agents/connectors", headers=hb).json()["connectors"]
    assert b["obscura_cdp_url"] == "" and not b["obscura_api_key_set"]
    assert client.post(f"/api/agents/runs/{rid}/review", json={"decision": "approved"}, headers=hb).status_code == 404


def test_market_endpoints_require_auth_and_validate(client, make_user):
    assert client.get("/api/market/role?role=x").status_code == 401
    h, _ = make_user("m@example.com")
    assert client.get("/api/market/role?role=", headers=h).status_code == 400
    r = client.get("/api/market/role?role=Data%20Analyst", headers=h)
    assert r.status_code == 200 and r.json()["sample_size"] == 0 and r.json()["low_data"] is True
    assert client.post("/api/market/learning-plan", json={"role": "x", "skills": "nope"}, headers=h).status_code == 400
