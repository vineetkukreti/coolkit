"""Discover: "Why you match" explanations and job → application handoff.

`why_match` is deterministic: it reuses the smart_filter dimension scorers and
compares the job text with the user's own career profile (passed in, so it is
per-user and testable). No LLM call.
"""

from __future__ import annotations

import re
import sqlite3

from services.smart_filter import _score_experience_fit, _score_location_fit, _score_role_match

_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director|vp)\b", re.I)
_JUNIOR = re.compile(r"\b(junior|jr\.?|graduate|intern|entry[- ]level|associate)\b", re.I)


def _skill_hits(text: str, skills) -> tuple[list[str], list[str]]:
    """(matched, not matched) profile skills, ordered by the user's weight."""
    if isinstance(skills, dict):
        ordered = sorted(skills, key=lambda s: -(skills.get(s) or 0))
    else:
        ordered = list(skills or [])
    low = text.lower()
    matched, unmatched = [], []
    for s in ordered:
        s_low = str(s).lower().strip()
        if not s_low:
            continue
        pat = r"(?<![a-z0-9])" + re.escape(s_low) + r"(?![a-z0-9])"
        (matched if re.search(pat, low) else unmatched).append(str(s))
    return matched, unmatched


def _jd_gaps(text: str, cp: dict) -> list[str]:
    """Skills the job asks for that are not in the profile (ATS keyword vocabulary,
    scoped to this user's profile via _skill_categories)."""
    try:
        from services.ats_scorer import _skill_categories, extract_jd_keywords
        jd = extract_jd_keywords(text, _skill_categories(cp)).get("skills", {})
    except Exception:
        return []
    have = {str(s).lower() for s in (cp.get("skills") or {})}
    return [s for s, cat in jd.items() if cat != "domains" and not any(s in h or h in s for h in have)]


def why_match(job: dict, cp: dict) -> dict:
    """Return {fit, bullets[3-5], matched_skills, gaps} for one job vs a career profile."""
    title = job.get("title") or job.get("role") or ""
    text = " ".join(str(job.get(k) or "") for k in ("title", "role", "description", "content", "company"))
    location = job.get("location") or ""
    skills = cp.get("skills") or {}

    if not (cp.get("target_roles") or skills):
        return {"status": "needs_profile", "fit": job.get("match_score"), "bullets": [
            {"kind": "setup", "tone": "neutral",
             "text": "Add target roles and skills to your profile to see why a job fits you."}],
            "matched_skills": [], "gaps": []}

    bullets = []
    matched, _ = _skill_hits(text, skills)
    if matched:
        bullets.append({"kind": "skills", "tone": "success",
                        "text": f"Matches your skills: {', '.join(matched[:5])}"})
    else:
        bullets.append({"kind": "skills", "tone": "neutral",
                        "text": "None of your listed skills appear in what we have of this posting"})

    gaps = _jd_gaps(text, cp)[:4]
    if gaps:
        bullets.append({"kind": "gaps", "tone": "warning", "text": f"Not on your profile: {', '.join(gaps)}"})

    role_score, role_reason = _score_role_match(title, text, cp)
    bullets.append({"kind": "role", "tone": "success" if role_score >= 8 else "neutral",
                    "text": f"Role: {role_reason}"})

    # Seniority: title signal vs the user's stated seniority / years.
    want = (cp.get("seniority") or "").lower()
    years = cp.get("years_experience")
    if _SENIOR.search(title):
        level = "senior"
    elif _JUNIOR.search(title):
        level = "junior"
    else:
        level = ""
    exp_score, exp_reason = _score_experience_fit(job.get("experience") or "", text, cp)
    if level:
        fits = (level == "senior" and (want in ("senior", "lead", "staff", "principal") or (years or 0) >= 5)) or \
               (level == "junior" and (want in ("junior", "entry", "mid", "") and (years or 0) <= 3))
        bullets.append({"kind": "seniority", "tone": "success" if fits else "warning",
                        "text": f"Seniority: {level} title" + (" fits your level" if fits else
                                f" vs your {want or (str(years) + ' years' if years not in (None, '') else 'level')}")})
    else:
        bullets.append({"kind": "seniority", "tone": "success" if exp_score >= 8 else "neutral",
                        "text": f"Experience: {exp_reason}"})

    loc_score, loc_reason = _score_location_fit(location, text, cp)
    bullets.append({"kind": "location", "tone": "success" if loc_score >= 8 else "warning" if loc_score < 5 else "neutral",
                    "text": f"Location: {loc_reason}" + (f" ({location})" if location else "")})

    # Fit 0-100 from the same dimensions (role 40, skills 30, location 20, experience 10).
    skill_ratio = min(1.0, len(matched) / 3) if skills else 0.5
    fit = round(role_score * 4 + skill_ratio * 30 + loc_score * 2 + exp_score * 1)
    return {"status": "ok", "fit": max(0, min(100, fit)), "bullets": bullets[:5],
            "matched_skills": matched, "gaps": gaps}


def company_signal(conn: sqlite3.Connection, company: str) -> dict | None:
    """Cached company signal from company_signals (never triggers a network scan here)."""
    if not company:
        return None
    try:
        from services.company_signals import _get_cached_signal
        sig = _get_cached_signal(conn, company)
    except Exception:
        return None
    if not sig:
        return None
    return {"signal": sig.get("signal"), "reasons": (sig.get("reasons") or [])[:3]}


def prepare_application(conn: sqlite3.Connection, job: dict) -> dict:
    """Save a job as a pending application and make sure it has a pipeline lead.
    Returns {status, lead_id, application_id, created}."""
    from db import log_application
    from routes.pipeline import _sync_applications_into_pipeline

    url = (job.get("url") or "").strip()
    if not url:
        return {"status": "error", "error": "Job has no URL"}
    platform = (job.get("platform") or "discover").lower()
    app_id = log_application(conn, platform=platform, job_url=url, job_title=job.get("title") or "",
                             company=job.get("company") or "", location=job.get("location") or "",
                             status="pending", apply_method="discover", post_id=job.get("post_id"))
    created = app_id is not None
    if app_id is None:
        row = conn.execute("SELECT id FROM applications WHERE job_url = ? ORDER BY id LIMIT 1", (url,)).fetchone()
        app_id = row["id"] if row else None
    if app_id is None:
        return {"status": "error", "error": "Could not save the job"}
    lead = conn.execute("SELECT id FROM pipeline_leads WHERE application_id = ?", (app_id,)).fetchone()
    if not lead:
        # A skipped/failed application is excluded by the sync; reopen it as pending.
        conn.execute("UPDATE applications SET status = 'pending' WHERE id = ? AND status NOT IN ('applied', 'pending')", (app_id,))
        _sync_applications_into_pipeline(conn)
        conn.commit()
        lead = conn.execute("SELECT id FROM pipeline_leads WHERE application_id = ?", (app_id,)).fetchone()
    if not lead:
        return {"status": "error", "error": "Could not create the application record"}
    _seed_saved_lead(conn, lead["id"], job, url)
    return {"status": "ok", "lead_id": lead["id"], "application_id": app_id, "created": created}


def _seed_saved_lead(conn: sqlite3.Connection, lead_id: int, job: dict, url: str) -> None:
    """A prepared job hasn't been sent yet: mark it Saved (not Applied) and hand the
    job description to Apply Studio so the user doesn't have to paste it again."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pipeline_leads)")}
    if "crm_stage" in cols:
        conn.execute("UPDATE pipeline_leads SET crm_stage = 'saved' WHERE id = ? AND crm_stage IS NULL", (lead_id,))
    has_studio = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='apply_studio'").fetchone()
    desc = (job.get("description") or "").strip()
    if has_studio and (desc or url):
        conn.execute("INSERT OR IGNORE INTO apply_studio (lead_id, jd_text, apply_url) VALUES (?, ?, ?)",
                     (lead_id, desc[:20000], url))
        if desc:
            conn.execute("UPDATE apply_studio SET jd_text = ? WHERE lead_id = ? AND COALESCE(jd_text, '') = ''",
                         (desc[:20000], lead_id))
    conn.commit()
