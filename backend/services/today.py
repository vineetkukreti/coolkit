"""Today screen: summary stats and a ranked "Next actions" feed.

Everything reads the current user's DB (the caller passes a connection opened
through db.init_db(), which resolves the per-user file from current_user_id).
Ranking is a pure function (`rank_actions`) so it can be tested without a DB.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

STALE_DAYS = 7            # an application with no movement for this long is stale
FOLLOWUP_DAYS = 7         # first/next follow-up after this many days without a reply
MAX_FOLLOWUPS = 2
HIGH_FIT_SCORE = 6.5      # smart_score is 0-10; >= this counts as a high-fit job
NEW_JOB_DAYS = 14         # only jobs collected in the last N days count as "new"
NO_ANSWER_REPLY_TYPES = {"rejection", "auto_reply", "bounce", "confirmation"}

# Filter group for each action kind (UI filters: all / followups / apply / prep).
KIND_GROUP = {"reply": "followups", "followup": "followups", "stale": "followups",
              "apply": "apply", "prep": "prep"}


def _days_since(ts: str | None, now: datetime) -> int:
    if not ts:
        return 0
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return 0
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return max(0, (now - d).days)


def priority(item: dict) -> float:
    """Higher = do sooner. Replies and interview prep beat everything; overdue
    follow-ups grow more urgent with age; high-fit jobs rank by fit; stale
    applications are a nudge, not an emergency."""
    kind, age = item["kind"], item.get("age_days", 0)
    if kind == "reply":
        return 100 + min(age, 10)
    if kind == "prep":
        return 90 + min(age, 10)
    if kind == "followup":
        return 70 + min(age - FOLLOWUP_DAYS, 20)
    if kind == "apply":
        fit = item.get("fit") or 0           # 0-100
        return 40 + fit / 4 - min(age, NEW_JOB_DAYS)
    if kind == "stale":
        return 30 + min(age, 30) / 3
    return 0


def rank_actions(items: list[dict], group: str = "all") -> list[dict]:
    """Dedupe (one action per lead, highest priority wins), filter and sort."""
    best: dict = {}
    for it in items:
        it = {**it, "group": KIND_GROUP.get(it["kind"], "followups"), "priority": round(priority(it), 2)}
        key = ("lead", it["lead_id"]) if it.get("lead_id") else (it["kind"], it["id"])
        if key not in best or it["priority"] > best[key]["priority"]:
            best[key] = it
    out = [i for i in best.values() if group in ("all", "", None) or i["group"] == group]
    out.sort(key=lambda i: (-i["priority"], i.get("title", "")))
    return out


def _q(conn, sql, params=()):
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.OperationalError:
        return []


def collect_actions(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    items: list[dict] = []

    # 1. Replies that need an answer: a reply arrived and nothing was sent after it.
    for r in _q(conn, """
        SELECT pl.id AS lead_id, pl.company, pl.role, pl.recipient_name, eo.id AS outreach_id,
               eo.reply_type, eo.reply_preview, eo.reply_detected_at, eo.last_followup_at
        FROM email_outreach eo LEFT JOIN pipeline_leads pl ON pl.outreach_id = eo.id
        WHERE eo.reply_detected_at IS NOT NULL
          AND (eo.last_followup_at IS NULL OR eo.last_followup_at < eo.reply_detected_at)
          AND COALESCE(pl.stage, 'replied') NOT IN ('rejected', 'offer')"""):
        if (r.get("reply_type") or "").lower() in NO_ANSWER_REPLY_TYPES:
            continue
        who = r.get("recipient_name") or r.get("company") or "A contact"
        items.append({
            "id": f"reply-{r['outreach_id']}", "kind": "reply", "lead_id": r.get("lead_id"),
            "title": f"{who} replied", "company": r.get("company") or "", "role": r.get("role") or "",
            "detail": (r.get("reply_preview") or "")[:140],
            "age_days": _days_since(r["reply_detected_at"], now), "since": r["reply_detected_at"],
            "action": {"label": "Draft with AI", "type": "draft_reply",
                       "to": f"/pipeline/{r['lead_id']}" if r.get("lead_id") else "/inbox"},
        })

    # 2. Follow-ups due on sent emails with no reply.
    for r in _q(conn, """
        SELECT eo.id AS outreach_id, eo.sent_at, eo.last_followup_at, COALESCE(eo.followup_count, 0) AS n,
               COALESCE(pl.company, eo.company) AS company, COALESCE(pl.role, eo.role) AS role,
               pl.id AS lead_id, pl.recipient_name, pl.stage
        FROM email_outreach eo LEFT JOIN pipeline_leads pl ON pl.outreach_id = eo.id
        WHERE eo.status = 'sent' AND eo.reply_detected_at IS NULL"""):
        if r["n"] >= MAX_FOLLOWUPS or (r.get("stage") or "applied") != "applied":
            continue
        age = _days_since(r.get("last_followup_at") or r.get("sent_at"), now)
        if age < FOLLOWUP_DAYS:
            continue
        items.append({
            "id": f"followup-{r['outreach_id']}", "kind": "followup", "lead_id": r.get("lead_id"),
            "title": f"Follow up with {r.get('recipient_name') or r.get('company') or 'your contact'}",
            "company": r.get("company") or "", "role": r.get("role") or "",
            "detail": f"No reply for {age} days" + (f" · follow-up {r['n'] + 1} of {MAX_FOLLOWUPS}" if r["n"] else ""),
            "age_days": age, "since": r.get("last_followup_at") or r.get("sent_at"),
            "action": {"label": "Draft with AI", "type": "draft_followup",
                       "to": f"/pipeline/{r['lead_id']}" if r.get("lead_id") else "/outreach"},
        })

    # 3. Interview prep.
    for r in _q(conn, "SELECT id, company, role, updated_at FROM pipeline_leads WHERE stage = 'interviewing'"):
        items.append({
            "id": f"prep-{r['id']}", "kind": "prep", "lead_id": r["id"],
            "title": f"Prepare for {r.get('company') or 'your'} interview",
            "company": r.get("company") or "", "role": r.get("role") or "",
            "detail": "Review the role, your stories and questions to ask",
            "age_days": _days_since(r.get("updated_at"), now), "since": r.get("updated_at"),
            "action": {"label": "Open", "type": "open", "to": f"/pipeline/{r['id']}"},
        })

    # 4. Stale applications (no movement for STALE_DAYS).
    for r in _q(conn, "SELECT id, company, role, updated_at, created_at FROM pipeline_leads WHERE stage = 'applied'"):
        ts = r.get("updated_at") or r.get("created_at")
        age = _days_since(ts, now)
        if age <= STALE_DAYS:
            continue
        items.append({
            "id": f"stale-{r['id']}", "kind": "stale", "lead_id": r["id"],
            "title": f"{r.get('role') or 'Application'} has gone quiet",
            "company": r.get("company") or "", "role": r.get("role") or "",
            "detail": f"No movement for {age} days", "age_days": age, "since": ts,
            "action": {"label": "Open", "type": "open", "to": f"/pipeline/{r['id']}"},
        })

    # 5. High-fit new jobs not acted on (no application, no lead).
    for r in _q(conn, """
        SELECT p.id, p.smart_score, p.created_at, p.post_url, p.apply_url, j.role, j.company, j.location
        FROM posts p LEFT JOIN jobs j ON j.post_id = p.id
        WHERE p.smart_score >= ? AND p.created_at >= datetime('now', ?)
          AND p.id NOT IN (SELECT post_id FROM pipeline_leads WHERE post_id IS NOT NULL)
          AND p.id NOT IN (SELECT post_id FROM applications WHERE post_id IS NOT NULL)
          AND COALESCE(p.apply_url, p.post_url, '') NOT IN (SELECT job_url FROM applications)
        ORDER BY p.smart_score DESC LIMIT 20""", (HIGH_FIT_SCORE, f"-{NEW_JOB_DAYS} days")):
        fit = round((r["smart_score"] or 0) * 10)
        items.append({
            "id": f"apply-{r['id']}", "kind": "apply", "lead_id": None, "post_id": r["id"],
            "title": r.get("role") or "New matching job",
            "company": r.get("company") or "", "role": r.get("role") or "",
            "detail": f"{fit}% fit" + (f" · {r['location']}" if r.get("location") else ""),
            "fit": fit, "age_days": _days_since(r.get("created_at"), now), "since": r.get("created_at"),
            "job": {"url": r.get("apply_url") or r.get("post_url") or "", "title": r.get("role") or "",
                    "company": r.get("company") or "", "location": r.get("location") or "", "post_id": r["id"]},
            "action": {"label": "Review & apply", "type": "prepare", "to": None},
        })
    return items


def next_actions(conn: sqlite3.Connection, group: str = "all", limit: int = 50) -> dict:
    all_items = rank_actions(collect_actions(conn))
    counts = {g: sum(1 for i in all_items if i["group"] == g) for g in ("followups", "apply", "prep")}
    counts["all"] = len(all_items)
    items = all_items if group in ("all", "", None) else [i for i in all_items if i["group"] == group]
    return {"status": "ok", "actions": items[:limit], "counts": counts}


def summary(conn: sqlite3.Connection) -> dict:
    """Stat cards + funnel for Today."""
    stages = {s: 0 for s in ("applied", "replied", "interviewing", "offer", "rejected")}
    for r in _q(conn, "SELECT stage, COUNT(*) AS c FROM pipeline_leads GROUP BY stage"):
        if r["stage"] in stages:
            stages[r["stage"]] = r["c"]
    total = sum(stages.values())
    responded = total - stages["applied"]
    actions = collect_actions(conn)
    saved = _q(conn, "SELECT COUNT(*) AS c FROM applications WHERE status = 'pending'")
    return {
        "status": "ok",
        "active_applications": stages["applied"] + stages["replied"] + stages["interviewing"],
        "response_rate": round(100 * responded / total) if total else None,
        "interviews_scheduled": stages["interviewing"],
        "followups_overdue": sum(1 for a in actions if a["kind"] == "followup"),
        "funnel": [
            {"stage": "saved", "label": "Saved", "count": saved[0]["c"] if saved else 0},
            {"stage": "applied", "label": "Applied", "count": total},
            {"stage": "screening", "label": "Replied", "count": responded - stages["rejected"]},
            {"stage": "interview", "label": "Interview", "count": stages["interviewing"] + stages["offer"]},
            {"stage": "offer", "label": "Offer", "count": stages["offer"]},
        ],
    }
