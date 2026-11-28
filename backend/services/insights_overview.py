"""Insights › Overview: job-search funnel, reply rate by channel / resume version,
time to response, and rule-based recommendations from pattern_analysis.

Per-user by construction: callers pass a connection from ``db.init_db()``.

Funnel stage definitions (what each count means, as implemented):
- Saved:     every tracked opportunity (pending/applied applications, pipeline leads,
             sent outreach emails).
- Applied:   applied or contacted (application submitted, lead created, or email sent).
- Replied:   any human reply, including rejections (pipeline stage past 'applied',
             email status 'replied', or an application outcome from the inbox tracker).
- Screen:    a positive reply ('interested' / interview invite) or later. coolkit has no
             separate screening stage yet, so this is an approximation.
- Interview: pipeline stage 'interviewing' or application outcome 'interviewing', or later.
- Offer:     pipeline stage / application outcome 'offer'.
Each opportunity is counted once at the furthest stage it reached; stage counts are
cumulative (an offer also counts as an interview, a reply, ...).
"""

from __future__ import annotations

import sqlite3
from statistics import median

FUNNEL_STAGES = ["Saved", "Applied", "Replied", "Screen", "Interview", "Offer"]
CHANNELS = ["email", "linkedin", "referral", "portal"]
LOW_DATA_THRESHOLD = 20  # below this many contacted opportunities, rates are noisy

_PIPELINE_RANK = {"applied": 1, "replied": 2, "rejected": 2, "interviewing": 4, "offer": 5}
_OUTCOME_RANK = {None: 1, "": 1, "rejected": 2, "interviewing": 4, "offer": 5}
_POSITIVE = ("interested",)
_INTERVIEW = ("interview",)


def compute_funnel(ranks: list[int]) -> list[dict]:
    """Cumulative funnel from each opportunity's furthest stage index (0..5).

    ``conversion`` is the share of the previous stage that reached this one,
    ``None`` for the first stage or when the previous stage is empty.
    """
    counts = [sum(1 for r in ranks if r >= i) for i in range(len(FUNNEL_STAGES))]
    out = []
    for i, name in enumerate(FUNNEL_STAGES):
        prev = counts[i - 1] if i else None
        conv = round(counts[i] / prev, 4) if prev else None
        out.append({"stage": name, "count": counts[i], "conversion": conv})
    return out


def _channel_from(source: str | None, outreach_type: str | None = None, platform: str | None = None) -> str:
    s = (source or "").lower()
    if (outreach_type or "").lower() == "referral" or "referral" in s:
        return "referral"
    p = (platform or "").lower()
    if "linkedin" in s or "linkedin" in p:
        return "linkedin"
    if s in ("email", "scraped", "paste", "manual", "sequence", "") and not p:
        return "email"
    return "portal"


def _email_rank(status: str | None, reply_type: str | None) -> int:
    rt = (reply_type or "").lower()
    if rt == "offer":
        return 5
    if rt in _INTERVIEW:
        return 4
    if rt in _POSITIVE:
        return 3
    if status == "replied":
        return 2
    return 1


def _has_column(conn, table: str, col: str) -> bool:
    return any(r[1] == col for r in conn.execute(f"PRAGMA table_info({table})"))


def collect_opportunities(conn: sqlite3.Connection) -> list[dict]:
    """One dict per opportunity: {rank, channel, contacted, replied, resume_version, response_days}."""
    opps: list[dict] = []
    linked_outreach: set[int] = set()
    linked_apps: set[int] = set()

    has_crm = "crm_stage" in {c[1] for c in conn.execute("PRAGMA table_info(pipeline_leads)")}
    crm_col = "pl.crm_stage" if has_crm else "NULL"
    for r in conn.execute(
        f"SELECT {crm_col} AS crm_stage, pl.stage, pl.source, pl.outreach_id, pl.application_id, eo.outreach_type, eo.reply_type, "
        "eo.status AS eo_status, eo.sent_at, eo.reply_detected_at, a.platform "
        "FROM pipeline_leads pl LEFT JOIN email_outreach eo ON eo.id = pl.outreach_id "
        "LEFT JOIN applications a ON a.id = pl.application_id"):
        if r["outreach_id"]:
            linked_outreach.add(r["outreach_id"])
        if r["application_id"]:
            linked_apps.add(r["application_id"])
        if r["crm_stage"] == "saved":
            # Prepared but not sent yet: counts as Saved only, not Applied/contacted.
            opps.append({"rank": 0, "channel": _channel_from(r["source"], r["outreach_type"], r["platform"]),
                         "contacted": False, "replied": False, "resume_version": None, "response_days": None})
            continue
        rank = _PIPELINE_RANK.get(r["stage"], 1)
        if rank == 2 and r["stage"] == "replied":
            rank = max(rank, min(_email_rank(r["eo_status"], r["reply_type"]), 3))
        opps.append({
            "rank": rank,
            "channel": _channel_from(r["source"], r["outreach_type"], r["platform"]),
            "contacted": True,
            "replied": rank >= 2,
            "resume_version": None,
            "response_days": _days(r["sent_at"], r["reply_detected_at"]),
        })

    has_resume_col = _has_column(conn, "applications", "resume_version")
    resume_sel = ", resume_version" if has_resume_col else ", NULL AS resume_version"
    for r in conn.execute(
        f"SELECT id, platform, status, outcome{resume_sel} FROM applications WHERE status IN ('pending', 'applied')"):
        if r["id"] in linked_apps:
            continue
        applied = r["status"] == "applied"
        rank = _OUTCOME_RANK.get(r["outcome"], 1) if applied else 0
        opps.append({
            "rank": rank,
            "channel": _channel_from("", None, r["platform"] or "portal"),
            "contacted": applied,
            "replied": rank >= 2,
            "resume_version": r["resume_version"],
            "response_days": None,
        })

    for r in conn.execute(
        "SELECT id, status, reply_type, outreach_type, source, sent_at, reply_detected_at FROM email_outreach "
        "WHERE status IN ('sent', 'replied') OR reply_detected_at IS NOT NULL"):
        if r["id"] in linked_outreach:
            continue
        rank = _email_rank("replied" if r["reply_detected_at"] else r["status"], r["reply_type"])
        opps.append({
            "rank": rank,
            "channel": _channel_from(r["source"] or "email", r["outreach_type"]),
            "contacted": True,
            "replied": rank >= 2,
            "resume_version": None,
            "response_days": _days(r["sent_at"], r["reply_detected_at"]),
        })
    return opps


def _days(sent_at, replied_at) -> float | None:
    from datetime import datetime
    if not sent_at or not replied_at:
        return None
    try:
        a = datetime.fromisoformat(str(sent_at).replace("T", " ").split(".")[0].split("+")[0])
        b = datetime.fromisoformat(str(replied_at).replace("T", " ").split(".")[0].split("+")[0])
    except ValueError:
        return None
    d = (b - a).total_seconds() / 86400
    return round(d, 2) if d >= 0 else None


def rate_table(opps: list[dict], key: str, order: list[str] | None = None) -> list[dict]:
    groups: dict[str, list[int]] = {}
    for o in opps:
        if not o["contacted"]:
            continue
        k = o.get(key)
        if k is None:
            continue
        g = groups.setdefault(k, [0, 0])
        g[0] += 1
        g[1] += 1 if o["replied"] else 0
    keys = order or sorted(groups)
    return [{key: k, "contacted": groups.get(k, [0, 0])[0], "replied": groups.get(k, [0, 0])[1],
             "rate": round(groups[k][1] / groups[k][0], 4) if groups.get(k, [0])[0] else None} for k in keys]


def get_overview(conn: sqlite3.Connection) -> dict:
    opps = collect_opportunities(conn)
    contacted = sum(1 for o in opps if o["contacted"])
    days = [o["response_days"] for o in opps if o["response_days"] is not None]

    from services.pattern_analysis import analyze_patterns
    try:
        pa = analyze_patterns(conn)
        recs = pa.get("recommendations", [])
        rec_sample = pa.get("metadata", {}).get("total_emails_sent", 0)
    except sqlite3.Error:
        recs, rec_sample = [], 0

    by_resume = rate_table(opps, "resume_version")
    return {
        "status": "ok",
        "sample_size": contacted,
        "low_data": contacted < LOW_DATA_THRESHOLD,
        "low_data_threshold": LOW_DATA_THRESHOLD,
        "funnel": compute_funnel([o["rank"] for o in opps]),
        "by_channel": rate_table(opps, "channel", CHANNELS),
        "by_resume_version": by_resume,
        "resume_version_tracked": bool(by_resume),
        "time_to_response": {
            "count": len(days),
            "median_days": round(median(days), 1) if days else None,
            "fastest_days": round(min(days), 1) if days else None,
            "slowest_days": round(max(days), 1) if days else None,
            "scope": "email replies with a detected reply time",
        },
        "recommendations": {
            "items": recs,
            "sample_size": rec_sample,
            "low_data": rec_sample < LOW_DATA_THRESHOLD,
            "source": "rule-based (pattern_analysis)",
        },
        "definitions": {
            "Screen": "Positive reply (interested or interview invite) or later. No separate screening stage is tracked yet.",
            "Replied": "Any human reply, including rejections.",
        },
    }
