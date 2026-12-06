"""Agent Hub: a catalog of job-search agents, per-user run log and approvals.

Runs live in the current user's own DB (`agent_runs`). A run moves
queued -> running -> done | needs_review | failed. Agents whose output is an
outbound action (an email to someone) always stop at needs_review; the user then
approves (optionally with edits) or rejects. Approval NEVER sends anything — at
most it saves an email draft (status 'draft') into email_outreach for the user
to send from Outreach.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from db import init_db
from worker_ctx import current_uid, run_with_user

STATUSES = ("queued", "running", "needs_review", "done", "failed")
REVIEW_DECISIONS = ("approved", "rejected")

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    agent           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'queued'
                    CHECK(status IN ('queued','running','needs_review','done','failed')),
    input_json      TEXT NOT NULL,
    output_json     TEXT,
    runner          TEXT,
    error           TEXT,
    review_decision TEXT CHECK(review_decision IN ('approved','rejected') OR review_decision IS NULL),
    reviewed_at     TEXT,
    cost_usd        REAL,
    created_at      TEXT DEFAULT (datetime('now')),
    started_at      TEXT,
    finished_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs(status);
"""

_TEXT = {"type": "text"}
_AREA = {"type": "textarea"}

CATALOG = {
    "market_scout": {
        "name": "Market scout", "output": "report", "outbound": False, "uses_browser": True,
        "description": "Researches a role or company on the public web (browser provider) and summarises "
                       "what employers ask for, with source URLs.",
        "fields": [{"key": "role", "label": "Role", **_TEXT, "required": True},
                   {"key": "company", "label": "Company (optional)", **_TEXT}],
    },
    "email_drafter": {
        "name": "Email drafter", "output": "email", "outbound": True,
        "description": "Drafts a cold email with the existing outreach email generator. Ends in review — "
                       "nothing is sent.",
        "fields": [{"key": "company", "label": "Company", **_TEXT, "required": True},
                   {"key": "role", "label": "Role", **_TEXT, "required": True},
                   {"key": "recipient_name", "label": "Recipient name", **_TEXT},
                   {"key": "recipient_email", "label": "Recipient email (to save a draft)", **_TEXT},
                   {"key": "context", "label": "Job post / context", **_AREA}],
    },
    "resume_tailor": {
        "name": "Resume tailor", "output": "latex", "outbound": False,
        "description": "Generates a LaTeX resume for a JD from your LinkedIn snapshot (Resume Builder). "
                       "Only uses facts and skills you already have.",
        "fields": [{"key": "role", "label": "Target role", **_TEXT, "required": True},
                   {"key": "jd_text", "label": "Job description", **_AREA}],
    },
    "followup_writer": {
        "name": "Follow-up writer", "output": "email", "outbound": True,
        "description": "Drafts a follow-up for a sent outreach email that is due (follow-up cadence). "
                       "Ends in review — nothing is sent.",
        "fields": [{"key": "outreach_id", "label": "Outreach ID (blank = most urgent)", **_TEXT}],
    },
    "interview_prep": {
        "name": "Interview prep", "output": "report", "outbound": False,
        "description": "Builds an interview prep pack for a company and role, grounded in your profile.",
        "fields": [{"key": "company", "label": "Company", **_TEXT, "required": True},
                   {"key": "role", "label": "Role", **_TEXT, "required": True}],
    },
    "market_pulse": {
        "name": "Job market pulse", "output": "report", "outbound": False, "uses_browser": True, "web": True,
        "description": "Live research: how much hiring there is for your roles right now, who is hiring, "
                       "which skills postings ask for and how that is changing. Cites sources.",
        "fields": [{"key": "role", "label": "Role (blank = your target roles)", **_TEXT},
                   {"key": "location", "label": "Location (blank = your locations)", **_TEXT}],
    },
    "salary_benchmark": {
        "name": "Salary benchmark", "output": "report", "outbound": False, "uses_browser": True, "web": True,
        "description": "Current pay bands for a role, location and experience level from public salary "
                       "data and postings, with sources and what pushes you to the top of the band.",
        "fields": [{"key": "role", "label": "Role (blank = your main role)", **_TEXT},
                   {"key": "location", "label": "Location (blank = your locations)", **_TEXT}],
    },
    "skill_gap_coach": {
        "name": "Skill gap coach", "output": "report", "outbound": False, "uses_browser": True, "web": True,
        "description": "Compares your profile with what current postings demand and writes a ranked "
                       "30/60/90-day plan: what to learn, what to build, how to show it.",
        "fields": [{"key": "role", "label": "Role (blank = your target roles)", **_TEXT}],
    },
    "company_finder": {
        "name": "Company finder", "output": "report", "outbound": False, "uses_browser": True, "web": True,
        "description": "Finds companies likely hiring for your roles (recent funding, open roles, your domain) "
                       "with careers-page links and why each fits you.",
        "fields": [{"key": "role", "label": "Role (blank = your target roles)", **_TEXT},
                   {"key": "focus", "label": "Focus (e.g. healthcare AI startups in India)", **_TEXT}],
    },
    "pipeline_strategist": {
        "name": "Pipeline strategist", "output": "report", "outbound": False,
        "description": "Reads your own application and outreach numbers and tells you what is working, "
                       "what is wasting time and what to change this week.",
        "fields": [],
    },
    "outreach_batch": {
        "name": "Batch outreach", "output": "emails", "outbound": True,
        "description": "Writes cold emails for your best not-yet-contacted leads in ONE AI call. "
                       "Ends in review — approving saves drafts, nothing is sent.",
        "fields": [{"key": "count", "label": "How many emails (1-15)", **_TEXT}],
    },
    "company_deep_dive": {
        "name": "Company deep-dive", "output": "report", "outbound": False, "uses_browser": True,
        "description": "Reads public web pages about a company and writes a briefing with sources.",
        "fields": [{"key": "company", "label": "Company", **_TEXT, "required": True},
                   {"key": "role", "label": "Role (optional)", **_TEXT}],
    },
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def public_catalog() -> list[dict]:
    return [{"id": k, **v} for k, v in CATALOG.items()]


# ─── Storage ────────────────────────────────────────────────────────────────

def _conn():
    conn = init_db()
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return _utcnow().strftime("%Y-%m-%d %H:%M:%S")


def _row(r) -> dict:
    d = dict(r)
    d["input"] = json.loads(d.pop("input_json") or "{}")
    d["output"] = json.loads(d.pop("output_json") or "null")
    return d


def get_run(run_id: int) -> dict | None:
    conn = _conn()
    try:
        r = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
    finally:
        conn.close()
    return _row(r) if r else None


def list_runs(status: str | None = None, limit: int = 100) -> list[dict]:
    conn = _conn()
    try:
        if status:
            rows = conn.execute("SELECT * FROM agent_runs WHERE status = ? ORDER BY id DESC LIMIT ?",
                                (status, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM agent_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows]


def _update(run_id: int, **fields) -> None:
    if "output" in fields:
        fields["output_json"] = json.dumps(fields.pop("output"), ensure_ascii=False, default=str)
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn = _conn()
    try:
        conn.execute(f"UPDATE agent_runs SET {cols} WHERE id = ?", (*fields.values(), run_id))
        conn.commit()
    finally:
        conn.close()


# ─── Validation & creation ──────────────────────────────────────────────────

def validate_inputs(agent: str, inputs: dict) -> tuple[dict, str]:
    spec = CATALOG.get(agent)
    if not spec:
        return {}, f"Unknown agent {agent!r}"
    if not isinstance(inputs, dict):
        return {}, "inputs must be an object"
    clean = {}
    for f in spec["fields"]:
        v = inputs.get(f["key"])
        v = "" if v is None else str(v).strip()
        limit = 20000 if f["type"] == "textarea" else 300
        if len(v) > limit:
            return {}, f"{f['label']} is too long (max {limit} characters)"
        if f.get("required") and not v:
            return {}, f"{f['label']} is required"
        clean[f["key"]] = v
    if agent == "followup_writer" and clean.get("outreach_id") and not clean["outreach_id"].isdigit():
        return {}, "Outreach ID must be a number"
    if agent == "outreach_batch":
        c = clean.get("count") or "8"
        if not c.isdigit() or not 1 <= int(c) <= 15:
            return {}, "How many emails must be a number from 1 to 15"
        clean["count"] = c
    return clean, ""


def create_run(agent: str, inputs: dict, runner: str | None = None, start: bool = True) -> dict:
    from services.agent_connectors import RUNNERS, get_connectors
    clean, err = validate_inputs(agent, inputs)
    if err:
        return {"status": "error", "message": err}
    if not runner:
        from services.agent_connectors import active_ai_engine
        runner = active_ai_engine() or get_connectors()["default_runner"]
    if runner not in RUNNERS:
        return {"status": "error", "message": f"Unknown runner {runner!r}"}
    conn = _conn()
    try:
        cur = conn.execute("INSERT INTO agent_runs (agent, status, input_json, runner) VALUES (?, 'queued', ?, ?)",
                           (agent, json.dumps(clean, ensure_ascii=False), runner))
        conn.commit()
        run_id = cur.lastrowid
    finally:
        conn.close()
    if start:
        threading.Thread(target=run_with_user(current_uid(), execute_run, run_id), daemon=True).start()
    return {"status": "ok", "message": f"{CATALOG[agent]['name']} queued", "run": get_run(run_id)}


# ─── Squads: several agents spawned at once, running in parallel ────────────

SQUADS = {
    "market_research": {
        "name": "Market research squad",
        "description": "Market pulse, salary benchmark, skill-gap plan and company list — all at once.",
        "agents": ["market_pulse", "salary_benchmark", "skill_gap_coach", "company_finder"],
    },
    "weekly_review": {
        "name": "Weekly review",
        "description": "Pipeline strategist on your numbers plus a fresh market pulse.",
        "agents": ["pipeline_strategist", "market_pulse"],
    },
}


def public_squads() -> list[dict]:
    return [{"id": k, **v, "agent_names": [CATALOG[a]["name"] for a in v["agents"]]} for k, v in SQUADS.items()]


def spawn_squad(squad: str, inputs: dict | None = None, runner: str | None = None) -> dict:
    spec = SQUADS.get(squad)
    if not spec:
        return {"status": "error", "message": f"Unknown squad {squad!r}"}
    inputs = inputs if isinstance(inputs, dict) else {}
    runs = []
    for agent in spec["agents"]:
        fields = {f["key"] for f in CATALOG[agent]["fields"]}
        res = create_run(agent, {k: v for k, v in inputs.items() if k in fields}, runner=runner)
        if res["status"] != "ok":
            return res
        runs.append(res["run"])
    return {"status": "ok", "message": f"{spec['name']}: {len(runs)} agents started", "runs": runs}


# ─── Execution ──────────────────────────────────────────────────────────────

def _web_context(query: str) -> tuple[str, list[dict]]:
    from services.agent_connectors import web_research
    res = web_research(query)
    if res.get("status") != "ok":
        return "", []
    pages = res["pages"]
    text = "\n\n".join(f"URL: {p['url']}\nTITLE: {p['title']}\nTEXT: {p['text'][:2500]}" for p in pages)
    return text, [{"url": p["url"], "title": p["title"]} for p in pages]


_REPORT_SYSTEM = ("You help a job seeker. Use only the candidate data and web pages provided; when you state a "
                  "fact from a web page, cite its URL. Never invent the candidate's experience. Write concise "
                  "markdown.")


def _report(runner: str, prompt: str, llm=None) -> tuple[dict, dict]:
    from services.agent_connectors import run_prompt
    res = run_prompt(runner, prompt, _REPORT_SYSTEM, llm=llm)
    return res, {"text": res.get("output", "")}


_WEB_TASKS = {
    "market_pulse": ("Research the CURRENT job market (last 3 months) for {role} in {location}. Cover: demand "
                     "and trend, types of companies hiring (name real examples with links to live postings or "
                     "careers pages), the skills and tools postings ask for most, seniority mix, and what is "
                     "changing. End with 5 concrete moves for this candidate.",
                     "{role} jobs {location} hiring demand skills 2026"),
    "salary_benchmark": ("Benchmark current pay for {role} in {location} for this candidate's experience. Give "
                         "bands (low / typical / top) from at least 3 public sources (salary sites, postings "
                         "with pay), note disagreements between sources, and list what moves someone to the "
                         "top of the band. Use the local currency.",
                         "{role} salary {location} 2026"),
    "skill_gap_coach": ("Compare this candidate with what current {role} postings and top practitioners show. "
                        "List gaps ranked by how often employers ask for them, then a 30/60/90-day plan: what "
                        "to learn, one portfolio project that proves it, and how to show it on the resume. Do "
                        "not list skills the candidate already has as gaps.",
                        "{role} job requirements skills 2026"),
    "company_finder": ("Find 15 companies likely hiring for {role}{focus}. Prefer recently funded companies and "
                       "ones with open roles now. For each: name, one line on why it fits THIS candidate, "
                       "careers or posting URL, and location / remote policy. Do not invent URLs.",
                       "{role} hiring companies {focus} careers"),
}


def _profile_defaults(inputs: dict) -> dict:
    from user_settings import get_career_profile
    cp = get_career_profile()
    roles = [r for r in (cp.get("target_roles") or []) if r]
    locs = [l for l in (cp.get("locations") or []) if l]
    out = dict(inputs)
    out["role"] = inputs.get("role") or (", ".join(roles[:4]) or "AI/ML Engineer")
    out["location"] = inputs.get("location") or (", ".join(locs[:3]) + (" or remote" if locs else "remote"))
    out["focus"] = f" — {inputs['focus']}" if inputs.get("focus") else ""
    return out


def _web_agent(agent: str, inputs: dict, runner: str, llm=None) -> tuple[dict, dict]:
    """CLI runners research the web themselves; the built-in runner gets pages
    fetched by the browser provider instead."""
    from services.agent_connectors import CLI_RUNNERS, run_prompt
    from user_settings import get_career_prompt_context
    task_t, query_t = _WEB_TASKS[agent]
    v = _profile_defaults(inputs)
    task = task_t.format(**v)
    cand = get_career_prompt_context()
    if runner in CLI_RUNNERS:
        prompt = (f"{task}\n\nUse web search and read the pages you cite. Today is "
                  f"{datetime.now(timezone.utc).date()}. Cite every factual claim with its URL. If you could "
                  f"not verify something, say so.\n\nCANDIDATE:\n{cand}")
        res = run_prompt(runner, prompt, _REPORT_SYSTEM, llm=llm, web=True)
        return res, {"text": res.get("output", ""), "web_sourced": res.get("runner") in CLI_RUNNERS,
                     "research": "agent web search"}
    web, sources = _web_context(query_t.format(**v).strip())
    prompt = f"{task}\n\nCANDIDATE:\n{cand}\n\nWEB PAGES:\n{web or '(web research unavailable - say so and keep claims general)'}"
    res, out = _report(runner, prompt, llm)
    out["sources"] = sources
    out["web_sourced"] = bool(sources)
    return res, out


def _pipeline_stats() -> dict:
    conn = init_db()
    q = lambda sql: [dict(r) for r in conn.execute(sql).fetchall()]
    try:
        return {
            "applications_by_method_status": q("SELECT apply_method, status, COUNT(*) n FROM applications GROUP BY 1, 2"),
            "applications_last_14_days": q("SELECT date(created_at) d, COUNT(*) n FROM applications "
                                           "WHERE created_at >= datetime('now','-14 days') GROUP BY 1"),
            "outreach_by_status": q("SELECT status, COUNT(*) n FROM email_outreach GROUP BY 1"),
            "reply_types": q("SELECT reply_type, COUNT(*) n FROM email_outreach WHERE reply_detected_at IS NOT NULL GROUP BY 1"),
            "replies_by_variant": q("SELECT variant_strategy, COUNT(*) sent, SUM(reply_detected_at IS NOT NULL) replies "
                                    "FROM email_outreach WHERE status IN ('sent','replied') GROUP BY 1"),
            "queued_jobs_by_relevance": q("SELECT domain_relevance, COUNT(*) n FROM posts GROUP BY 1"),
        }
    except Exception as e:  # tables differ across older DBs
        return {"error": str(e)[:200]}
    finally:
        conn.close()


def _uncontacted_leads(n: int) -> list[dict]:
    conn = init_db()
    try:
        rows = conn.execute(
            "SELECT p.id, p.email, p.author_name, p.author_headline, p.content, p.domain_relevance, p.post_url "
            "FROM posts p WHERE COALESCE(p.email,'') <> '' AND p.is_hiring = 1 AND NOT EXISTS ("
            " SELECT 1 FROM email_outreach o WHERE lower(o.recipient_email) = lower(p.email)) "
            "ORDER BY CASE p.domain_relevance WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, p.id DESC "
            "LIMIT ?", (n * 3,)).fetchall()
    finally:
        conn.close()
    from services.email_service import is_email_blocked
    out, seen = [], set()
    for r in rows:
        d = dict(r)
        e = (d.get("email") or "").lower()
        if e in seen or is_email_blocked(e):
            continue
        seen.add(e)
        out.append(d)
        if len(out) >= n:
            break
    return out


def _execute_agent(agent: str, inputs: dict, runner: str, llm=None) -> dict:
    """Returns {status: ok|error, output, runner, cost_usd, message}."""
    from user_settings import get_career_prompt_context
    if agent in _WEB_TASKS:
        res, out = _web_agent(agent, inputs, runner, llm)
    elif agent == "pipeline_strategist":
        stats = _pipeline_stats()
        prompt = ("Here are this job seeker's own numbers. Say what is working, what is wasting effort and the "
                  "5 most valuable changes for this week, each tied to a number below. Be blunt and specific.\n\n"
                  f"CANDIDATE:\n{get_career_prompt_context()}\n\nNUMBERS (JSON):\n{json.dumps(stats, default=str)[:12000]}")
        res, out = _report(runner, prompt, llm)
        out["data_used"] = list(stats)
    elif agent == "outreach_batch":
        leads = _uncontacted_leads(int(inputs.get("count") or 8))
        if not leads:
            return {"status": "error", "message": "No uncontacted hiring leads with an email address."}
        from services.email_service import generate_emails_batch
        posts = [{"content": l.get("content") or "", "author_name": l.get("author_name") or "",
                  "author_headline": l.get("author_headline") or "", "is_hiring": True,
                  "domain_relevance": l.get("domain_relevance") or "", "post_url": l.get("post_url") or ""}
                 for l in leads]
        drafts = generate_emails_batch(posts, llm=llm)
        emails = [{"to": l["email"], "subject": d["subject"], "body": d["body"], "post_id": l["id"]}
                  for l, d in zip(leads, drafts) if d.get("body")]
        if not emails:
            return {"status": "error", "message": (drafts[0].get("error") if drafts else "") or "No emails written"}
        return {"status": "ok", "runner": runner, "output": {"emails": emails, "skipped": len(leads) - len(emails)}}
    elif agent in ("market_scout", "company_deep_dive"):
        subject = inputs.get("company") or inputs.get("role")
        query = (f"{inputs['role']} job requirements skills {inputs.get('company', '')}"
                 if agent == "market_scout" else f"{inputs['company']} company news products culture")
        web, sources = _web_context(query.strip())
        prompt = (f"Task: {'research the market for' if agent == 'market_scout' else 'brief me on'} {subject}"
                  f"{' for the role ' + inputs['role'] if inputs.get('role') and agent != 'market_scout' else ''}.\n"
                  f"Candidate: {get_career_prompt_context()}\n\n"
                  f"WEB PAGES:\n{web or '(web research unavailable — say so and keep claims general)'}")
        res, out = _report(runner, prompt, llm)
        out["sources"] = sources
        out["web_sourced"] = bool(sources)
    elif agent == "interview_prep":
        if runner == "builtin":
            from services.ai_tools import interview_prep
            data = interview_prep(inputs["company"], inputs["role"])
            if "error" in data:
                return {"status": "error", "message": data["error"]}
            return {"status": "ok", "output": {"data": data}, "runner": "builtin"}
        prompt = (f"Prepare an interview prep pack for {inputs['role']} at {inputs['company']}: likely rounds, "
                  f"questions, topics to review, questions to ask.\nCandidate: {get_career_prompt_context()}")
        res, out = _report(runner, prompt, llm)
    elif agent == "resume_tailor":
        from services.resume_builder import generate_resume
        r = generate_resume(inputs["role"], inputs.get("jd_text", ""))
        if "error" in r:
            return {"status": "error", "message": r["error"]}
        return {"status": "ok", "output": {"latex": r["latex"], "warnings": r.get("warnings", [])},
                "runner": "builtin"}
    elif agent == "email_drafter":
        from services.email_service import generate_email
        r = generate_email({"company": inputs["company"], "role": inputs["role"],
                            "author_name": inputs.get("recipient_name", ""), "content": inputs.get("context", ""),
                            "is_hiring": True})
        if r.get("error") or not r.get("body"):
            return {"status": "error", "message": r.get("error") or "Email generator returned nothing"}
        return {"status": "ok", "runner": "builtin",
                "output": {"email": {"to": inputs.get("recipient_email", ""), "subject": r.get("subject", ""),
                                     "body": r["body"]}}}
    elif agent == "followup_writer":
        from services.followup_cadence import analyze_followups
        conn = init_db()
        try:
            entries = analyze_followups(conn).get("entries") or []
        finally:
            conn.close()
        oid = inputs.get("outreach_id")
        entry = next((e for e in entries if str(e.get("outreach_id")) == oid), None) if oid else \
            (entries[0] if entries else None)
        if not entry:
            return {"status": "error", "message": "No matching sent outreach email needs a follow-up."}
        prompt = (f"Write a short, polite follow-up email (under 120 words) to {entry.get('recipient_name') or 'the recipient'} "
                  f"about {entry.get('role') or 'the role'} at {entry.get('company') or 'their company'}. Original subject: "
                  f"{entry.get('subject') or ''}. Follow-ups already sent: {entry.get('followup_count', 0)}.\n"
                  f"Candidate: {get_career_prompt_context()}\nReturn JSON only: {{\"subject\": \"...\", \"body\": \"...\"}}")
        from services.agent_connectors import run_prompt
        res = run_prompt(runner, prompt, "You write concise follow-up emails. JSON only.", llm=llm)
        if res.get("status") != "ok":
            return {"status": "error", "message": res.get("message", "runner failed")}
        import re
        m = re.search(r"\{.*\}", res["output"], re.DOTALL)
        try:
            data = json.loads(m.group(0)) if m else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not data.get("body"):
            return {"status": "error", "message": "Could not parse the follow-up draft."}
        return {"status": "ok", "runner": res.get("runner"), "cost_usd": res.get("cost_usd"),
                "output": {"email": {"to": entry.get("recipient_email", ""), "subject": str(data.get("subject", "")),
                                     "body": str(data["body"]), "outreach_id": entry.get("outreach_id")}}}
    else:
        return {"status": "error", "message": f"Unknown agent {agent!r}"}

    if res.get("status") != "ok":
        return {"status": "error", "message": res.get("message", "runner failed")}
    if res.get("fallback_reason"):
        out["fallback_reason"] = res["fallback_reason"]
    return {"status": "ok", "output": out, "runner": res.get("runner", runner), "cost_usd": res.get("cost_usd")}


def execute_run(run_id: int, llm=None) -> dict | None:
    run = get_run(run_id)
    if not run or run["status"] != "queued":
        return run
    _update(run_id, status="running", started_at=_now())
    try:
        res = _execute_agent(run["agent"], run["input"], run["runner"] or "builtin", llm=llm)
    except Exception as e:  # noqa: BLE001 — recorded on the run
        res = {"status": "error", "message": f"{type(e).__name__}: {str(e)[:300]}"}
    if res["status"] != "ok":
        _update(run_id, status="failed", error=res.get("message", "failed"), finished_at=_now())
    else:
        final = "needs_review" if CATALOG[run["agent"]]["outbound"] else "done"
        _update(run_id, status=final, output=res["output"], runner=res.get("runner") or run["runner"],
                cost_usd=res.get("cost_usd"), finished_at=_now())
    return get_run(run_id)


# ─── Approvals ──────────────────────────────────────────────────────────────

def review_run(run_id: int, decision: str, edited_output: dict | None = None) -> dict:
    """needs_review -> done with decision approved/rejected. Never sends anything."""
    if decision not in REVIEW_DECISIONS:
        return {"status": "error", "message": "decision must be approved or rejected", "code": 400}
    run = get_run(run_id)
    if not run:
        return {"status": "error", "message": "Run not found", "code": 404}
    if run["status"] != "needs_review":
        return {"status": "error", "message": f"Run is {run['status']}, not awaiting review", "code": 409}
    output = run["output"] or {}
    if decision == "approved" and isinstance(output.get("emails"), list):
        keep = None
        if isinstance(edited_output, dict) and isinstance(edited_output.get("emails"), list):
            keep = edited_output["emails"]
        emails = keep if keep is not None else output["emails"]
        ids = [i for i in (_save_email_draft(e) for e in emails if isinstance(e, dict)) if i]
        output = {**output, "emails": emails, "draft_outreach_ids": ids}
        _update(run_id, status="done", review_decision=decision, reviewed_at=_now(), output=output)
        return {"status": "ok", "message": f"Approved — {len(ids)} drafts saved in Outreach. Nothing was sent.",
                "run": get_run(run_id)}
    if decision == "approved" and edited_output is not None:
        if not isinstance(edited_output, dict) or not isinstance(edited_output.get("email"), dict):
            return {"status": "error", "message": "edited output must contain an email object", "code": 400}
        e = edited_output["email"]
        output = {**output, "email": {**(output.get("email") or {}),
                                      **{k: str(e.get(k, ""))[:20000] for k in ("to", "subject", "body")}},
                  "edited": True}
    message = "Rejected — nothing was sent." if decision == "rejected" else "Approved — nothing was sent."
    if decision == "approved":
        draft_id = _save_email_draft(output.get("email") or {})
        if draft_id:
            output["draft_outreach_id"] = draft_id
            message = "Approved and saved as a draft in Outreach — nothing was sent."
    _update(run_id, status="done", review_decision=decision, reviewed_at=_now(), output=output)
    return {"status": "ok", "message": message, "run": get_run(run_id)}


def _save_email_draft(email: dict) -> int | None:
    to = (email.get("to") or "").strip()
    if not to or "@" not in to or not email.get("body"):
        return None
    conn = init_db()
    try:
        cur = conn.execute(
            "INSERT INTO email_outreach (recipient_email, subject, body, status, source) VALUES (?, ?, ?, 'draft', 'agent')",
            (to, email.get("subject", ""), email["body"]))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()
