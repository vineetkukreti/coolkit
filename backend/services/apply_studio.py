"""Apply Studio: prepare one application end to end (match, resume, cover letter, questions, review).

All state lives in the current user's DB (`apply_studio`, keyed by pipeline lead).
Everything the user sees as "evidence" comes from their own LinkedIn snapshot and
profile. Nothing is ever submitted unless `submit()` is called with confirm=True.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from datetime import datetime

log = logging.getLogger(__name__)

STEPS = ("match", "resume", "cover", "questions", "review")
TONES = ("professional", "warm", "concise", "enthusiastic")
MAX_JD = 20000
MAX_QUESTIONS = 40

# Evidence kinds that show the user actually did something (vs. only listing a skill).
STRONG_KINDS = {"experience", "project", "achievement", "about"}


# ───────────────────────────────────────────────
# State
# ───────────────────────────────────────────────

def _lead(conn, lead_id: int) -> dict | None:
    row = conn.execute(
        """SELECT pl.*, p.content AS post_content, p.post_url, p.post_date, p.created_at AS post_created_at,
                  p.author_name, p.author_headline, p.apply_url AS post_apply_url
           FROM pipeline_leads pl LEFT JOIN posts p ON p.id = pl.post_id WHERE pl.id = ?""",
        (lead_id,),
    ).fetchone()
    return dict(row) if row else None


def _row(conn, lead_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM apply_studio WHERE lead_id = ?", (lead_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d["state"] = json.loads(d.pop("state_json") or "{}")
    except json.JSONDecodeError:
        d["state"] = {}
    return d


def _ensure(conn, lead: dict) -> dict:
    row = _row(conn, lead["id"])
    if row:
        return row
    jd = (lead.get("post_content") or "")[:MAX_JD]
    url = lead.get("post_apply_url") or lead.get("post_url") or ""
    conn.execute("INSERT OR IGNORE INTO apply_studio (lead_id, jd_text, apply_url) VALUES (?, ?, ?)",
                 (lead["id"], jd, url))
    conn.commit()
    return _row(conn, lead["id"])


def _write(conn, lead_id: int, **cols):
    sets = ", ".join(f"{k} = ?" for k in cols)
    vals = [json.dumps(v) if k == "state_json" else v for k, v in cols.items()]
    conn.execute(f"UPDATE apply_studio SET {sets}, updated_at = datetime('now') WHERE lead_id = ?",
                 (*vals, lead_id))
    conn.commit()


def _event(conn, lead_id: int, event_type: str, title: str, content: str = ""):
    conn.execute("INSERT INTO pipeline_events (lead_id, event_type, title, content) VALUES (?, ?, ?, ?)",
                 (lead_id, event_type, title, content))


def start_from_job(conn, post_id: int | None = None, url: str = "", title: str = "", company: str = "",
                   location: str = "", jd_text: str = "") -> dict:
    """Find or create the pipeline lead for a job, then its studio row. Returns {status, lead_id}."""
    url = (url or "").strip()
    if post_id is not None:
        post = conn.execute(
            """SELECT p.id, p.post_url, p.apply_url, p.content,
                      (SELECT j.role FROM jobs j WHERE j.post_id = p.id LIMIT 1) AS role,
                      (SELECT j.company FROM jobs j WHERE j.post_id = p.id LIMIT 1) AS company,
                      (SELECT j.location FROM jobs j WHERE j.post_id = p.id LIMIT 1) AS location
               FROM posts p WHERE p.id = ?""", (post_id,)).fetchone()
        if not post:
            return {"status": "error", "code": "not_found", "message": "That job is not in your saved jobs."}
        existing = conn.execute("SELECT id FROM pipeline_leads WHERE post_id = ? ORDER BY id LIMIT 1",
                                (post_id,)).fetchone()
        title, company, location = post["role"] or title, post["company"] or company, post["location"] or location
        url = post["apply_url"] or post["post_url"] or url
        jd_text = jd_text or post["content"] or ""
    else:
        if not url and not (title and company):
            return {"status": "error", "code": "bad_request", "message": "Give a job id, or a URL, or a title and company."}
        existing = None
        if url:
            existing = conn.execute(
                """SELECT pl.id FROM pipeline_leads pl LEFT JOIN apply_studio s ON s.lead_id = pl.id
                   LEFT JOIN applications a ON a.id = pl.application_id
                   WHERE s.apply_url = ? OR a.job_url = ? ORDER BY pl.id LIMIT 1""", (url, url)).fetchone()
    if existing:
        lead_id = existing["id"]
    else:
        # pipeline_leads.stage has a fixed CHECK (applied..rejected) with no "saved" value; the
        # studio row's status ('draft') is what says this application has not been sent yet.
        cur = conn.execute(
            """INSERT INTO pipeline_leads (post_id, recipient_email, recipient_name, role, company, location, stage, source)
               VALUES (?, '', '', ?, ?, ?, 'applied', 'studio')""",
            (post_id, (title or "")[:200], (company or "")[:200], (location or "")[:200]))
        lead_id = cur.lastrowid
        _event(conn, lead_id, "studio_started", "Preparing in Apply Studio", "Not submitted yet")
        conn.commit()
    lead = _lead(conn, lead_id)
    row = _ensure(conn, lead)
    patch = {}
    if url and not row.get("apply_url"):
        patch["apply_url"] = url
    if jd_text and not row.get("jd_text"):
        patch["jd_text"] = jd_text[:MAX_JD]
    if patch:
        _write(conn, lead_id, **patch)
    return {"status": "ok", "lead_id": lead_id, "created": not existing}


def save_state(conn, lead_id: int, patch: dict) -> dict:
    """Autosave. Accepts step, jd_text, apply_url and a `state` dict merged one level deep."""
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    row = _ensure(conn, lead)
    cols = {}
    if "step" in patch:
        if patch["step"] not in STEPS:
            return {"status": "error", "code": "bad_request", "message": f"step must be one of {', '.join(STEPS)}"}
        cols["step"] = patch["step"]
    if "jd_text" in patch:
        jd = str(patch["jd_text"] or "")
        if len(jd) > MAX_JD:
            return {"status": "error", "code": "bad_request", "message": "Job description too long (max 20,000 characters)."}
        cols["jd_text"] = jd
    if "apply_url" in patch:
        u = str(patch["apply_url"] or "").strip()
        if u and not re.match(r"https?://", u):
            return {"status": "error", "code": "bad_request", "message": "Apply URL must start with http:// or https://"}
        cols["apply_url"] = u[:2000]
    if isinstance(patch.get("state"), dict):
        state = row["state"]
        for k, v in patch["state"].items():
            if k not in ("resume", "cover", "questions", "kit"):
                continue
            if isinstance(v, dict) and isinstance(state.get(k), dict):
                state[k] = {**state[k], **v}
            else:
                state[k] = v
        cols["state_json"] = state
    if cols:
        _write(conn, lead_id, **cols)
    return {"status": "ok", "saved_at": datetime.now().isoformat(timespec="seconds")}


# ───────────────────────────────────────────────
# Evidence + requirement matching (pure, testable)
# ───────────────────────────────────────────────

def build_evidence(snapshot: dict | None, profile: dict | None, career: dict | None) -> list[dict]:
    """The user's own facts, each with a stable id the LLM can cite (E1, E2, ...)."""
    snapshot, profile, career = snapshot or {}, profile or {}, career or {}
    items = []

    def add(kind, source, label, text):
        text = (text or "").strip()
        if text:
            items.append({"id": f"E{len(items) + 1}", "kind": kind, "source": source,
                          "label": label[:120], "text": text[:1500]})

    for e in snapshot.get("experience") or []:
        role = " at ".join(x for x in (e.get("title"), e.get("company")) if x)
        add("experience", "LinkedIn", f"Experience · {role}", "\n".join([e.get("title") or ""] + list(e.get("bullets") or [])))
    for p in snapshot.get("projects") or []:
        add("project", "LinkedIn", f"Project · {p.get('name', '')}",
            " ".join([p.get("name") or "", p.get("description") or "", ", ".join(p.get("skills") or [])]))
    if snapshot.get("about"):
        add("about", "LinkedIn", "About", snapshot["about"])
    for ed in snapshot.get("education") or []:
        add("education", "LinkedIn", f"Education · {ed.get('school', '')}",
            " ".join(x for x in (ed.get("degree"), ed.get("field"), ed.get("school")) if x))
    if snapshot.get("skills"):
        add("skills", "LinkedIn", "LinkedIn skills", ", ".join(snapshot["skills"]))
    for a in profile.get("achievements") or []:
        if isinstance(a, str):
            add("achievement", "Profile", "Profile achievement", a)
    for p in profile.get("projects") or []:
        if isinstance(p, dict) and p.get("name"):
            add("project", "Profile", f"Project · {p['name']}",
                f"{p['name']} {p.get('description', '')} {', '.join(p.get('tech') or p.get('skills') or [])}")
    if profile.get("education") and isinstance(profile["education"], str):
        add("education", "Profile", "Profile education", profile["education"])
    if profile.get("skills_summary"):
        add("skills", "Profile", "Profile skills", str(profile["skills_summary"]))
    cskills = list((career.get("skills") or {}).keys()) if isinstance(career.get("skills"), dict) else list(career.get("skills") or [])
    if cskills:
        add("skills", "Career profile", "Career profile skills", ", ".join(cskills))
    return items


def _term_re(term: str):
    return re.compile(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])")


def _snippet(text: str, term: str, width: int = 70) -> str:
    low = text.lower()
    m = _term_re(term).search(low)
    if not m:
        return text[:width * 2]
    a, b = max(0, m.start() - width), min(len(text), m.end() + width)
    return ("…" if a else "") + text[a:b].replace("\n", " ").strip() + ("…" if b < len(text) else "")


def _ev_ref(e: dict, term: str) -> dict:
    return {"id": e["id"], "source": e["source"], "label": e["label"], "quote": _snippet(e["text"], term)}


def match_skill(term: str, evidence: list[dict]) -> dict:
    """met: shown in experience/projects; partial: only listed as a skill, or a multi-word term
    whose words all appear in one strong item; missing: nothing in the user's data."""
    rx = _term_re(term)
    strong = [e for e in evidence if e["kind"] in STRONG_KINDS and rx.search(e["text"].lower())]
    if strong:
        return {"status": "met", "evidence": [_ev_ref(e, term) for e in strong[:3]]}
    listed = [e for e in evidence if rx.search(e["text"].lower())]
    if listed:
        return {"status": "partial", "note": "Listed as a skill, but no example in your experience or projects.",
                "evidence": [_ev_ref(e, term) for e in listed[:2]]}
    words = [w for w in re.findall(r"[a-z0-9+#.]+", term.lower()) if len(w) > 2]
    if len(words) > 1:
        for e in evidence:
            if e["kind"] in STRONG_KINDS and all(_term_re(w).search(e["text"].lower()) for w in words):
                return {"status": "partial", "note": "Related wording in your experience, not this exact term.",
                        "evidence": [_ev_ref(e, words[0])]}
    return {"status": "missing", "note": "Not found in your LinkedIn snapshot or profile.", "evidence": []}


def match_requirements(jd_text: str, evidence: list[dict], career: dict | None = None,
                       categories: dict | None = None) -> list[dict]:
    """JD requirements (skills, years, education, certifications), each marked met/partial/missing."""
    from services.ats_scorer import extract_jd_keywords
    career = career or {}
    jd = extract_jd_keywords(jd_text or "", categories)
    reqs = []
    for skill, cat in sorted(jd["skills"].items(), key=lambda kv: (kv[1], kv[0])):
        reqs.append({"label": skill, "kind": "skill", "category": cat, **match_skill(skill, evidence)})
    if jd["experience_years"]:
        need = max(jd["experience_years"])
        have = career.get("years_experience")
        try:
            have = float(have) if have not in (None, "") else None
        except (TypeError, ValueError):
            have = None
        if have is None:
            st = {"status": "missing", "note": "Add your years of experience to your career profile.", "evidence": []}
        else:
            ref = [{"id": "", "source": "Career profile", "label": "Years of experience", "quote": f"{have:g} years"}]
            st = ({"status": "met", "evidence": ref} if have >= need else
                  {"status": "partial", "note": f"About {need - have:g} year(s) short.", "evidence": ref} if have >= need - 1 else
                  {"status": "missing", "note": f"Asks for {need}+ years; your profile says {have:g}.", "evidence": ref})
        reqs.append({"label": f"{need}+ years experience", "kind": "experience", **st})
    edu_ev = [e for e in evidence if e["kind"] == "education"]
    for edu in dict.fromkeys(jd["education"]):
        hit = [e for e in edu_ev if _term_re(edu).search(e["text"].lower())]
        if hit:
            reqs.append({"label": edu, "kind": "education", "status": "met", "evidence": [_ev_ref(e, edu) for e in hit[:2]]})
        elif edu_ev:
            reqs.append({"label": edu, "kind": "education", "status": "partial",
                         "note": "You have education listed, but not this exact degree.", "evidence": [_ev_ref(edu_ev[0], "")]})
        else:
            reqs.append({"label": edu, "kind": "education", "status": "missing", "note": "No education in your data.", "evidence": []})
    for cert in jd["certifications"]:
        reqs.append({"label": cert, "kind": "certification", **match_skill(cert, evidence)})
    return reqs


def _summary(reqs: list[dict]) -> dict:
    out = {"met": 0, "partial": 0, "missing": 0}
    for r in reqs:
        out[r["status"]] += 1
    return out


def _latex_text(tex: str) -> str:
    t = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", " ", tex or "")
    return re.sub(r"[{}\\]", " ", t)


def _hiring_insight(conn, lead: dict) -> list[dict]:
    """Known people at the company: the post author and people already contacted. Empty if none."""
    company = (lead.get("company") or "").strip()
    people = []
    if lead.get("author_name"):
        people.append({"name": lead["author_name"], "detail": lead.get("author_headline") or "Posted this job",
                       "source": "Job post"})
    if company:
        rows = conn.execute(
            """SELECT recipient_email, MAX(status) AS status FROM email_outreach
               WHERE lower(company) = lower(?) AND recipient_email != '' GROUP BY recipient_email LIMIT 5""",
            (company,)).fetchall()
        for r in rows:
            people.append({"name": r["recipient_email"], "detail": f"You emailed them ({r['status'] or 'draft'})",
                           "source": "Outreach"})
        rows = conn.execute(
            """SELECT DISTINCT recipient_name, recipient_email FROM pipeline_leads
               WHERE lower(company) = lower(?) AND id != ? AND recipient_name != '' AND recipient_name IS NOT NULL
                 AND recipient_email NOT LIKE 'application@%' AND recipient_email != '' LIMIT 5""",
            (company, lead["id"])).fetchall()
        for r in rows:
            people.append({"name": r["recipient_name"], "detail": r["recipient_email"], "source": "Pipeline"})
    seen, out = set(), []
    for p in people:
        if p["name"].lower() not in seen:
            seen.add(p["name"].lower())
            out.append(p)
    return out


def _age_days(lead: dict) -> int | None:
    for k in ("post_date", "post_created_at"):
        v = lead.get(k)
        if not v:
            continue
        try:
            return max(0, (datetime.now() - datetime.fromisoformat(str(v)[:19].replace("T", " "))).days)
        except ValueError:
            continue
    return None


def _load_sources():
    from services.resume_builder import get_latest_snapshot
    from user_settings import get_career_profile, get_profile
    latest = get_latest_snapshot()
    return (latest or {}).get("snapshot"), get_profile(), get_career_profile(), bool(latest)


def analyze_match(conn, lead_id: int) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    row = _ensure(conn, lead)
    from services.ats_scorer import compute_ats_score, extract_jd_keywords, _skill_categories
    from extractors.fitness import is_relevant_role
    snapshot, profile, career, has_snapshot = _load_sources()
    evidence = build_evidence(snapshot, profile, career)
    jd = row.get("jd_text") or ""
    cats = _skill_categories(career)
    reqs = match_requirements(jd, evidence, career, cats) if jd.strip() else []
    before = compute_ats_score(jd) if jd.strip() else None
    after = None
    tex = (row["state"].get("resume") or {}).get("latex")
    if tex and jd.strip():
        res_low = _latex_text(tex).lower()
        found = {s: 1 for s in extract_jd_keywords(jd, cats)["skills"] if _term_re(s).search(res_low)}
        after = compute_ats_score(jd, resume_skills=found) if found else {"ats_score": 0}
    role_fit = None
    try:
        role_fit = bool(is_relevant_role(lead.get("role") or "", career))
    except Exception:  # fitness rules are best-effort context only
        pass
    return {
        "status": "ok",
        "has_jd": bool(jd.strip()),
        "has_snapshot": has_snapshot,
        "score_before": (before or {}).get("ats_score"),
        "score_label": (before or {}).get("label"),
        "score_after": (after or {}).get("ats_score"),
        "role_fit": role_fit,
        "requirements": reqs,
        "summary": _summary(reqs),
        "hiring_insight": _hiring_insight(conn, lead),
    }


# ───────────────────────────────────────────────
# Studio payload
# ───────────────────────────────────────────────

def _kit(row: dict, profile: dict) -> list[dict]:
    st = row["state"]
    qs = st.get("questions") or []
    answered = sum(1 for q in qs if (q.get("answer") or "").strip())
    kit = st.get("kit") or {}
    portfolio = kit.get("portfolio") or profile.get("website") or profile.get("github") or ""
    return [
        {"key": "resume", "label": "Tailored resume", "done": bool((st.get("resume") or {}).get("latex"))},
        {"key": "cover", "label": "Cover letter approved", "done": bool((st.get("cover") or {}).get("approved"))},
        {"key": "questions", "label": f"Questions {answered}/{len(qs)}", "done": bool(qs) and answered == len(qs),
         "optional": not qs},
        {"key": "referral", "label": "Referral ask", "done": bool(kit.get("referral_done")), "optional": True},
        {"key": "portfolio", "label": "Portfolio link", "done": bool(portfolio), "value": portfolio, "optional": True},
    ]


def get_studio(conn, lead_id: int) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    row = _ensure(conn, lead)
    from user_settings import get_profile
    url = row.get("apply_url") or ""
    return {
        "status": "ok",
        "lead": {k: lead.get(k) for k in ("id", "role", "company", "location", "stage", "source", "post_id", "created_at")},
        "step": row["step"],
        "studio_status": row["status"],
        "submitted_at": row["submitted_at"],
        "jd_text": row["jd_text"] or "",
        "apply_url": url,
        "job_url": lead.get("post_url") or url,
        "easy_apply": "linkedin.com/jobs" in url,
        "posting_age_days": _age_days(lead),
        "state": row["state"],
        "kit": _kit(row, get_profile()),
        "updated_at": row["updated_at"],
    }


# ───────────────────────────────────────────────
# Resume
# ───────────────────────────────────────────────

def tailor_resume(conn, lead_id: int, llm=None) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    row = _ensure(conn, lead)
    from services.resume_builder import generate_resume
    res = generate_resume(lead.get("role") or "", row.get("jd_text") or "", llm=llm)
    if "error" in res:
        return {"status": "error", "code": res.get("code") or "resume_error", "message": res["error"]}
    resume = {"latex": res["latex"], "removed": res.get("warnings") or [],
              "generated_at": datetime.now().isoformat(timespec="seconds"), "role": res.get("role")}
    save_state(conn, lead_id, {"state": {"resume": resume}})
    return {"status": "ok", "resume": resume}


# ───────────────────────────────────────────────
# Cover letter
# ───────────────────────────────────────────────

COVER_SYSTEM = (
    "You write job application cover letters using ONLY facts from the candidate's evidence list. "
    "Never invent employers, titles, numbers, skills, degrees or results. If the evidence does not support "
    "a point, leave it out. Return JSON only."
)

COVER_PROMPT = """Write a cover letter for the role below.

Role: {role}
Company: {company}
Tone: {tone}
Length: 3 or 4 short paragraphs, under 320 words in total.

Job description (for what to emphasise; it is NOT evidence about the candidate):
{jd}

Candidate evidence (the only facts you may state about the candidate):
{evidence}
{refine}
Rules:
- Every paragraph that states something about the candidate must cite the evidence ids it uses.
- Do not mention skills, tools, numbers or employers that are not in the evidence.
- Do not use placeholder text such as [Your Name].

Return exactly this JSON:
{{"paragraphs": [{{"text": "...", "sources": ["E1", "E3"]}}]}}"""

_CLAIM_VERBS = re.compile(
    r"\b(built|led|lead|developed|designed|managed|shipped|launched|worked|delivered|created|implemented|"
    r"reduced|increased|improved|grew|founded|architected|deployed|scaled|owned|drove|achieved|won|"
    r"have\s+\d|years?\s+of)\b", re.I)
_FIRST_PERSON = re.compile(r"\b(i|i've|i'm|my|me|we)\b", re.I)
_ORG_RE = re.compile(r"\b(?:at|with|for|joined)\s+([A-Z][\w&.\-]+(?:\s+[A-Z][\w&.\-]+){0,3})")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]


def filter_claims(paragraphs: list, evidence: list[dict], known_skills: set[str], company: str = "",
                  jd_text: str = "") -> tuple[list[dict], list[dict]]:
    """Drop sentences that state unverifiable things about the candidate.

    Returns (kept paragraphs with resolved source chips, removed [{text, reason}]).
    """
    from services.resume_builder import _numbers
    by_id = {e["id"]: e for e in evidence}
    corpus = "\n".join(e["text"] for e in evidence)
    corpus_low = corpus.lower()
    corpus_nums = _numbers(corpus)
    jd_nums = _numbers(jd_text)
    kept, removed = [], []
    for p in paragraphs if isinstance(paragraphs, list) else []:
        if isinstance(p, str):
            p = {"text": p, "sources": []}
        if not isinstance(p, dict):
            continue
        srcs = [by_id[s] for s in (p.get("sources") or []) if isinstance(s, str) and s in by_id]
        good = []
        for s in _sentences(str(p.get("text") or "")):
            about_me = bool(_FIRST_PERSON.search(s))
            reason = None
            if about_me:
                bad_nums = _numbers(s) - corpus_nums - jd_nums
                if bad_nums:
                    reason = f"Number not in your profile: {', '.join(sorted(bad_nums))}"
            if not reason and about_me:
                low = s.lower()
                extra = sorted(k for k in known_skills if len(k) > 1 and _term_re(k).search(low)
                               and not _term_re(k).search(corpus_low))
                if extra:
                    reason = f"Skill not in your profile: {', '.join(extra[:3])}"
            if not reason and about_me:
                for org in _ORG_RE.findall(s):
                    if org.lower() not in corpus_low and org.lower() != (company or "").lower() \
                            and not (company and org.lower() in company.lower()):
                        reason = f"Organisation not in your profile: {org}"
                        break
            if not reason and about_me and not srcs and _CLAIM_VERBS.search(s):
                reason = "No source in your profile for this claim"
            if reason:
                removed.append({"text": s, "reason": reason})
            else:
                good.append(s)
        if good:
            kept.append({"text": " ".join(good),
                         "sources": [{"id": e["id"], "label": e["label"], "source": e["source"]} for e in srcs]})
    return kept, removed


def _word_count(paragraphs: list[dict]) -> int:
    return sum(len(p["text"].split()) for p in paragraphs)


def draft_cover_letter(conn, lead_id: int, tone: str = "professional", refine: str = "", llm=None) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    if tone not in TONES:
        return {"status": "error", "code": "bad_request", "message": f"tone must be one of {', '.join(TONES)}"}
    refine = (refine or "").strip()[:1000]
    row = _ensure(conn, lead)
    snapshot, profile, career, _ = _load_sources()
    evidence = build_evidence(snapshot, profile, career)
    if not any(e["kind"] in STRONG_KINDS for e in evidence):
        return {"status": "error", "code": "no_evidence",
                "message": "Your profile has no experience or projects yet. Scan LinkedIn in Resume Builder or add achievements first."}
    prev = (row["state"].get("cover") or {}).get("paragraphs") or []
    refine_block = ""
    if refine:
        prev_text = "\n\n".join(p.get("text", "") for p in prev)
        refine_block = f"\nCurrent draft:\n{prev_text}\n\nRevise it following this request (still only using the evidence): {refine}\n"
    prompt = COVER_PROMPT.format(
        role=lead.get("role") or "the role", company=lead.get("company") or "the company", tone=tone,
        jd=(row.get("jd_text") or "Not provided.")[:4000],
        evidence="\n".join(f"[{e['id']}] {e['label']}: {e['text'][:600]}" for e in evidence[:30]),
        refine=refine_block)
    if llm is None:
        from llm.client import call_cloud_llm
        llm = lambda p, s, m, t: call_cloud_llm(p, system_prompt=s, max_tokens=m, temperature=t)  # noqa: E731
    t0 = time.time()
    try:
        raw = llm(prompt, COVER_SYSTEM, 1500, 0.4)
    except Exception as e:
        return {"status": "error", "code": "llm_error", "message": f"AI provider failed: {e}"}
    log.info("apply_studio cover letter LLM call: %.1fs", time.time() - t0)
    from services.resume_builder import _extract_json
    try:
        data = _extract_json(raw)
    except (ValueError, json.JSONDecodeError):
        return {"status": "error", "code": "llm_parse", "message": "AI returned an unreadable draft. Try Regenerate."}
    from services.ats_scorer import ALL_KNOWN_SKILLS
    known = {s.lower() for s in ALL_KNOWN_SKILLS}
    kept, removed = filter_claims((data or {}).get("paragraphs") if isinstance(data, dict) else None,
                                  evidence, known, lead.get("company") or "", row.get("jd_text") or "")
    if not kept:
        return {"status": "error", "code": "llm_empty", "message": "Nothing in the draft could be verified against your profile. Try Regenerate."}
    cover = {"paragraphs": kept, "removed": removed, "tone": tone, "word_count": _word_count(kept),
             "approved": False, "generated_at": datetime.now().isoformat(timespec="seconds")}
    save_state(conn, lead_id, {"state": {"cover": cover}})
    return {"status": "ok", "cover": cover}


def add_profile_evidence(text: str) -> dict:
    """User confirms a removed claim is true: store it as a profile achievement (per user)."""
    text = (text or "").strip()
    if not text or len(text) > 500:
        return {"status": "error", "code": "bad_request", "message": "Write the achievement in 1 to 500 characters."}
    from user_settings import get_profile, save_profile
    ach = [a for a in (get_profile().get("achievements") or []) if isinstance(a, str)]
    if text not in ach:
        ach.append(text)
        save_profile({"achievements": ach})
    return {"status": "ok", "message": "Added to your profile achievements."}


# ───────────────────────────────────────────────
# Questions
# ───────────────────────────────────────────────

def parse_questions(text: str) -> list[str]:
    out = []
    for line in (text or "").splitlines():
        q = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip()
        if len(q) > 3 and q not in out:
            out.append(q[:500])
    return out[:MAX_QUESTIONS]


def prefill_questions(conn, lead_id: int, text: str) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    from services.answer_bank import lookup
    qs = parse_questions(text)
    if not qs:
        return {"status": "error", "code": "bad_request", "message": "Paste at least one question, one per line."}
    items = []
    for q in qs:
        hit = lookup(conn, q, lead.get("company") or "")
        items.append({"question": q, "answer": hit["answer"] if hit else "",
                      "source": "bank" if hit else "", "saved": bool(hit)})
    conn.commit()
    save_state(conn, lead_id, {"state": {"questions": items}})
    return {"status": "ok", "questions": items, "prefilled": sum(1 for i in items if i["answer"])}


def save_answers(conn, lead_id: int, items: list) -> dict:
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    if not isinstance(items, list):
        return {"status": "error", "code": "bad_request", "message": "items must be a list"}
    clean = [{"question": str(i.get("question") or "")[:500], "answer": str(i.get("answer") or "")[:4000],
              "source": i.get("source") or "", "saved": False}
             for i in items[:MAX_QUESTIONS] if isinstance(i, dict) and i.get("question")]
    from services.answer_bank import remember
    n = remember(conn, [i for i in clean if i["answer"].strip()], company=lead.get("company") or "", source="user")
    for i in clean:
        i["saved"] = bool(i["answer"].strip())
    save_state(conn, lead_id, {"state": {"questions": clean}})
    return {"status": "ok", "saved": n, "questions": clean}


# ───────────────────────────────────────────────
# Submit (only on explicit confirmation)
# ───────────────────────────────────────────────

def _platform(url: str) -> str:
    for host in ("linkedin", "naukri", "greenhouse", "lever", "workday", "ashby", "indeed", "wellfound"):
        if host in url:
            return host
    return "studio"


def mark_applied(conn, lead_id: int, method: str = "studio") -> dict:
    from db import log_application
    lead = _lead(conn, lead_id)
    row = _ensure(conn, lead)
    url = row.get("apply_url") or lead.get("post_url") or f"studio://lead/{lead_id}"
    app_id = log_application(conn, platform=_platform(url), job_url=url, job_title=lead.get("role") or "",
                             company=lead.get("company") or "", location=lead.get("location") or "",
                             status="applied", apply_method=method, post_id=lead.get("post_id"))
    if app_id is None:
        r = conn.execute("SELECT id FROM applications WHERE job_url = ?", (url,)).fetchone()
        app_id = r["id"] if r else None
    conn.execute("""UPDATE pipeline_leads SET stage = 'applied', application_id = COALESCE(application_id, ?),
                    updated_at = datetime('now') WHERE id = ?""", (app_id, lead_id))
    st = row["state"]
    parts = ["resume" if (st.get("resume") or {}).get("latex") else None,
             "cover letter" if (st.get("cover") or {}).get("approved") else None,
             f"{len(st.get('questions') or [])} answers" if st.get("questions") else None]
    _event(conn, lead_id, "applied", "Applied via Apply Studio",
           f"Method: {method}. Kit: {', '.join(p for p in parts if p) or 'none'}")
    conn.execute("UPDATE apply_studio SET status = 'applied', step = 'review', submitted_at = datetime('now'), "
                 "updated_at = datetime('now') WHERE lead_id = ?", (lead_id,))
    conn.commit()
    return {"status": "ok", "message": "Marked as applied.", "apply_url": url if url.startswith("http") else "",
            "application_id": app_id}


def _start_easy_apply(lead_id: int, lead: dict, url: str) -> dict:
    """Run the existing Easy Apply review flow for this one job. The form is filled, then it waits
    for the user's Submit/Skip on /api/auto-apply/review. Nothing is sent without that second click."""
    from browser_guard import browser_allowed, BROWSER_OWNER_ONLY_MESSAGE
    from services import auto_apply as aa
    from services.browser_service import browser_state
    from worker_ctx import current_uid, run_with_user
    from db import init_db
    if not browser_allowed():
        return {"status": "error", "code": "browser_owner_only", "message": BROWSER_OWNER_ONLY_MESSAGE}
    page = browser_state.get("page")
    if not page:
        return {"status": "error", "code": "browser_not_connected", "message": "Start the browser and log in to LinkedIn first."}
    with aa._apply_lock:
        if aa.auto_apply_state["running"]:
            return {"status": "error", "code": "busy", "message": "Auto Apply is already running. Wait for it to finish."}
        aa.auto_apply_state["running"] = True
        aa.auto_apply_state["review"] = True  # always stop before LinkedIn's submit
        aa.auto_apply_state["status"] = "running"
    job = {"id": lead.get("post_id"), "role": lead.get("role") or "", "company": lead.get("company") or "",
           "location": lead.get("location") or "", "post_url": url, "apply_url": url, "source": "linkedin"}

    def _worker():
        conn = init_db()
        try:
            conn.execute("UPDATE apply_studio SET status = 'submitting' WHERE lead_id = ?", (lead_id,))
            conn.commit()
            result = aa.AutoApplyEngine(conn, page=page)._easy_apply(job)
            if result.get("status") == "applied":
                mark_applied(conn, lead_id, method="linkedin_easy_apply")
            else:
                conn.execute("UPDATE apply_studio SET status = 'draft' WHERE lead_id = ?", (lead_id,))
                _event(conn, lead_id, "apply_failed", "Easy Apply not submitted", result.get("error") or "")
                conn.commit()
        except Exception as e:  # keep the studio usable after a browser failure
            log.exception("studio easy apply failed")
            conn.execute("UPDATE apply_studio SET status = 'draft' WHERE lead_id = ?", (lead_id,))
            _event(conn, lead_id, "apply_failed", "Easy Apply error", str(e)[:300])
            conn.commit()
        finally:
            with aa._apply_lock:
                aa.auto_apply_state["running"] = False
                aa.auto_apply_state["status"] = "done"
            conn.close()

    threading.Thread(target=run_with_user(current_uid(), _worker), daemon=True).start()
    return {"status": "started", "message": "Filling the Easy Apply form. Review it, then press Submit to send."}


def submit(conn, lead_id: int, confirm: bool = False, method: str = "mark_applied") -> dict:
    """The only path that records or sends an application. Requires confirm=True (an explicit click)."""
    if confirm is not True:
        return {"status": "error", "code": "confirmation_required",
                "message": "Nothing was submitted. Confirm explicitly to submit."}
    lead = _lead(conn, lead_id)
    if not lead:
        return {"status": "error", "code": "not_found", "message": "Application not found."}
    row = _ensure(conn, lead)
    if row["status"] == "applied":
        return {"status": "error", "code": "already_applied", "message": "This application is already marked as applied."}
    if row["status"] == "submitting":
        return {"status": "error", "code": "busy", "message": "Submission already in progress."}
    if method == "easy_apply":
        url = row.get("apply_url") or lead.get("post_url") or ""
        if "linkedin.com/jobs" not in url:
            return {"status": "error", "code": "not_easy_apply", "message": "This job is not a LinkedIn Easy Apply posting."}
        return _start_easy_apply(lead_id, lead, url)
    if method != "mark_applied":
        return {"status": "error", "code": "bad_request", "message": "method must be 'mark_applied' or 'easy_apply'"}
    return mark_applied(conn, lead_id)
