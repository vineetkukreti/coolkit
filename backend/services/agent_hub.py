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
    return clean, ""


def create_run(agent: str, inputs: dict, runner: str | None = None, start: bool = True) -> dict:
    from services.agent_connectors import RUNNERS, get_connectors
    clean, err = validate_inputs(agent, inputs)
    if err:
        return {"status": "error", "message": err}
    runner = runner or get_connectors()["default_runner"]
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


def _execute_agent(agent: str, inputs: dict, runner: str, llm=None) -> dict:
    """Returns {status: ok|error, output, runner, cost_usd, message}."""
    from user_settings import get_career_prompt_context
    if agent in ("market_scout", "company_deep_dive"):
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
