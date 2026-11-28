"""Market Intel: per-role demand, skills, seniority and salary computed from the
current user's own scraped jobs, plus "your coverage" against the user's evidence
(career profile, latest LinkedIn snapshot, uploaded resume).

Everything here is per-user: the DB comes from `db.init_db()` (current_user_id
contextvar) and evidence from `user_settings` / `resume_builder`. No owner-specific
data is hardcoded; skills not in the tech taxonomy are matched from the user's own
career-profile skills so non-tech careers still get useful output.
"""

from __future__ import annotations

import json
import re
import statistics
import time
from datetime import datetime, timedelta, timezone

from services.skills_intel import (TECH_TAXONOMY, _experience_bucket, _parse_experience,
                                   regex_extract_skills)

WINDOW_DAYS = 30
LOW_DATA_THRESHOLD = 20
TOP_N = 15
MAX_ROLE_LEN = 120

_STOP = {"and", "or", "of", "the", "a", "an", "for", "in", "at", "to", "with", "&", "-", "/"}

_SENIORITY = [
    ("intern", re.compile(r"\b(intern|internship|trainee|apprentice)\b", re.I)),
    ("junior / entry", re.compile(r"\b(junior|jr\.?|entry[\s-]?level|graduate|associate)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?)\b", re.I)),
    ("lead / staff / principal", re.compile(r"\b(lead|staff|principal|architect)\b", re.I)),
    ("manager / head / director", re.compile(r"\b(manager|head|director|vp|chief)\b", re.I)),
]

_CUR = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR"}
_SAL_RANGE = re.compile(
    r"([$£€₹])\s?(\d[\d,]*(?:\.\d+)?)\s?([kK])?\s*(?:-|–|—|to)\s*[$£€₹]?\s?(\d[\d,]*(?:\.\d+)?)\s?([kK])?")
_SAL_LPA = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*(?:LPA|lpa|lakhs?\b|lacs?\b)")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ─── Role matching & data ───────────────────────────────────────────────────

def role_tokens(role: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9+#.]+", (role or "").lower()) if t not in _STOP]


def _role_aliases(role: str) -> list[str]:
    try:
        from user_settings import get_role_keywords
        for name, aliases in (get_role_keywords() or {}).items():
            if name.strip().lower() == role.strip().lower():
                return [a for a in aliases if isinstance(a, str) and a.strip()]
    except Exception:
        pass
    return []


def title_matches(title: str, role: str, aliases: list[str] | None = None) -> bool:
    """All significant words of the role (or of one alias) appear in the job title."""
    words = set(re.findall(r"[a-z0-9+#.]+", (title or "").lower()))
    for cand in [role] + list(aliases or []):
        toks = role_tokens(cand)
        if toks and all(t in words for t in toks):
            return True
    return False


def _parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None


def _role_postings(conn, role: str, now: datetime) -> tuple[list[dict], list[dict]]:
    """(recent, prior) postings for the role, using the scrape date (jobs.created_at)."""
    since = (now - timedelta(days=2 * WINDOW_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    rows = conn.execute(
        """SELECT j.id, j.role, j.company, j.experience, j.created_at,
                  COALESCE(p.full_content, p.content) AS content
           FROM jobs j JOIN posts p ON p.id = j.post_id
           WHERE j.created_at >= ?""", (since,)).fetchall()
    aliases = _role_aliases(role)
    cutoff = now - timedelta(days=WINDOW_DAYS)
    recent, prior = [], []
    for r in rows:
        r = dict(r)
        if not title_matches(r.get("role") or "", role, aliases):
            continue
        ts = _parse_ts(r.get("created_at"))
        if ts is None:
            continue
        (recent if ts >= cutoff else prior).append(r)
    return recent, prior


# ─── Skill matching ─────────────────────────────────────────────────────────

def _user_extra_skills() -> list[str]:
    """Career-profile skills not covered by the tech taxonomy (keeps this profile-neutral)."""
    try:
        from user_settings import get_resume_skills
        names = list((get_resume_skills() or {}).keys())
    except Exception:
        names = []
    tax = {k.lower() for k in TECH_TAXONOMY}
    return [n for n in names if isinstance(n, str) and n.strip() and n.lower() not in tax][:100]


def skill_in_text(skill: str, text: str) -> bool:
    if not text or not skill:
        return False
    entry = TECH_TAXONOMY.get(skill) or TECH_TAXONOMY.get(skill.lower())
    if entry:
        return any(p.search(text) for p in entry[1])
    return re.search(r"(?<![\w])" + re.escape(skill) + r"(?![\w])", text, re.I) is not None


def _posting_skills(content: str, extra: list[str]) -> set[str]:
    found = {s["skill"] for s in regex_extract_skills(content or "")}
    for sk in extra:
        if skill_in_text(sk, content or ""):
            found.add(sk)
    return found


# ─── Seniority & salary ─────────────────────────────────────────────────────

def seniority_level(title: str) -> str:
    for label, rx in _SENIORITY:
        if rx.search(title or ""):
            return label
    return "unspecified"


def parse_salary(text: str) -> tuple[str, float, float] | None:
    """(currency, low, high) annual-ish figures, or None. Hourly-looking values are ignored."""
    if not text:
        return None
    m = _SAL_RANGE.search(text)
    if m:
        def num(v, k):
            x = float(v.replace(",", ""))
            return x * 1000 if k else x
        lo, hi = num(m.group(2), m.group(3)), num(m.group(4), m.group(5) or m.group(3))
        if lo > hi:
            lo, hi = hi, lo
        if lo >= 1000:
            return _CUR[m.group(1)], lo, hi
    m = _SAL_LPA.search(text)
    if m:
        lo, hi = float(m.group(1)) * 100000, float(m.group(2)) * 100000
        if 0 < lo <= hi:
            return "INR", lo, hi
    return None


def _pct(n: int, d: int) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


# ─── Role stats ─────────────────────────────────────────────────────────────

def role_market(conn, role: str, now: datetime | None = None) -> dict:
    role = (role or "").strip()
    if not role:
        return {"status": "error", "message": "Choose or type a role."}
    if len(role) > MAX_ROLE_LEN:
        return {"status": "error", "message": f"Role is too long (max {MAX_ROLE_LEN} characters)."}
    if not role_tokens(role):
        return {"status": "error", "message": "Role must contain at least one word."}
    now = now or _utcnow()
    recent, prior = _role_postings(conn, role, now)
    extra = _user_extra_skills()

    def counts(rows):
        c: dict[str, int] = {}
        for r in rows:
            for sk in _posting_skills(r.get("content") or "", extra):
                c[sk] = c.get(sk, 0) + 1
        return c

    rc, pc = counts(recent), counts(prior)
    n, np_ = len(recent), len(prior)
    top = sorted(rc.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]
    top_skills = [{"skill": s, "count": c, "pct": _pct(c, n),
                   "category": (TECH_TAXONOMY.get(s) or ("Your skills",))[0]} for s, c in top]

    rising = []
    if n and np_:
        for s, c in rc.items():
            delta = _pct(c, n) - _pct(pc.get(s, 0), np_)
            if delta > 0 and c >= 2:
                rising.append({"skill": s, "pct_now": _pct(c, n), "pct_prior": _pct(pc.get(s, 0), np_),
                               "delta_pts": round(delta, 1)})
        rising.sort(key=lambda x: -x["delta_pts"])
        rising = rising[:8]

    levels: dict[str, int] = {}
    exp: dict[str, int] = {}
    salaries: dict[str, list[tuple[float, float]]] = {}
    for r in recent:
        lv = seniority_level(r.get("role") or "")
        levels[lv] = levels.get(lv, 0) + 1
        b = _experience_bucket(_parse_experience(r.get("experience") or "") or
                               _parse_experience(r.get("content") or "") or "")
        exp[b] = exp.get(b, 0) + 1
        sal = parse_salary(r.get("content") or "")
        if sal:
            salaries.setdefault(sal[0], []).append((sal[1], sal[2]))

    salary = []
    for cur, ranges in sorted(salaries.items(), key=lambda kv: -len(kv[1])):
        mids = [(lo + hi) / 2 for lo, hi in ranges]
        salary.append({"currency": cur, "postings": len(ranges), "min": min(lo for lo, _ in ranges),
                       "max": max(hi for _, hi in ranges), "median_mid": statistics.median(mids)})

    change = None if np_ == 0 else round(100.0 * (n - np_) / np_, 1)
    return {
        "status": "ok", "role": role, "window_days": WINDOW_DAYS,
        "sample_size": n, "prior_sample_size": np_,
        "low_data": n < LOW_DATA_THRESHOLD, "low_data_threshold": LOW_DATA_THRESHOLD,
        "demand": {"last_30d": n, "prior_30d": np_, "change_pct": change},
        "top_skills": top_skills, "rising_skills": rising,
        "seniority": [{"level": k, "count": v, "pct": _pct(v, n)} for k, v in
                      sorted(levels.items(), key=lambda kv: -kv[1])],
        "experience": [{"bucket": k, "count": v, "pct": _pct(v, n)} for k, v in
                       sorted(exp.items(), key=lambda kv: -kv[1])],
        "salary": salary,
        "computed_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    }


def role_options() -> dict:
    from user_settings import get_target_roles
    roles = [r for r in (get_target_roles() or []) if isinstance(r, str) and r.strip()]
    return {"status": "ok", "roles": roles}


# ─── Coverage ───────────────────────────────────────────────────────────────

def _snapshot_text(snapshot: dict | None) -> str:
    if not snapshot:
        return ""
    return json.dumps({k: snapshot.get(k) for k in ("headline", "about", "experience", "projects", "skills",
                                                     "certifications")}, ensure_ascii=False, default=str)


def gather_evidence() -> dict:
    """Current user's evidence texts. Each value is plain text ('' if unavailable)."""
    import user_settings as us
    profile_bits = list((us.get_resume_skills() or {}).keys())
    prof = us.get_profile() or {}
    profile_bits += [str(prof.get("skills_summary") or ""), json.dumps(prof.get("projects") or [], default=str),
                     json.dumps(prof.get("achievements") or [], default=str)]
    try:
        from services.resume_builder import get_latest_snapshot
        latest = get_latest_snapshot()
    except Exception:
        latest = None
    try:
        from services.career_profile import _resume_text
        resume_text = _resume_text()[0]
    except Exception:
        resume_text = ""
    return {"profile": " | ".join(b for b in profile_bits if b),
            "snapshot": _snapshot_text(latest["snapshot"]) if latest else "",
            "resume": resume_text or ""}


def classify_skill(skill: str, evidence: dict) -> dict:
    """on_resume / evidence_not_on_resume / missing, with where the evidence came from."""
    sources = [k for k in ("profile", "snapshot") if skill_in_text(skill, evidence.get(k) or "")]
    if skill_in_text(skill, evidence.get("resume") or ""):
        return {"skill": skill, "status": "on_resume", "evidence": ["resume"] + sources}
    if sources:
        return {"skill": skill, "status": "evidence_not_on_resume", "evidence": sources}
    return {"skill": skill, "status": "missing", "evidence": []}


def coverage_pct(items: list[dict]) -> float:
    return _pct(sum(1 for i in items if i["status"] == "on_resume"), len(items))


def compute_coverage(market: dict, evidence: dict | None = None) -> dict:
    evidence = evidence if evidence is not None else gather_evidence()
    items = []
    for s in market.get("top_skills") or []:
        c = classify_skill(s["skill"], evidence)
        c["pct"] = s.get("pct")
        items.append(c)
    return {"status": "ok", "role": market.get("role"), "items": items,
            "coverage_pct": coverage_pct(items),
            "has_resume": bool(evidence.get("resume")), "has_snapshot": bool(evidence.get("snapshot")),
            "has_profile": bool(evidence.get("profile"))}


def role_report(conn, role: str, now: datetime | None = None) -> dict:
    market = role_market(conn, role, now)
    if market["status"] != "ok":
        return market
    return {**market, "coverage": compute_coverage(market)}


# ─── Improve resume ─────────────────────────────────────────────────────────

def improve_resume(conn, role: str, jd_text: str = "", llm=None, now: datetime | None = None,
                   evidence: dict | None = None) -> dict:
    """Regenerate the resume emphasising evidenced-but-not-on-resume skills. Missing
    skills are never sent as focus. Returns before/after estimated coverage."""
    from services.resume_builder import generate_resume
    market = role_market(conn, role, now)
    if market["status"] != "ok":
        return market
    cov = compute_coverage(market, evidence)
    items = cov["items"]
    if not items:
        return {"status": "error", "message": "No skill data for this role yet — run a scrape first."}
    focus = [i["skill"] for i in items if i["status"] == "evidence_not_on_resume"]
    res = generate_resume(role, jd_text, llm=llm, focus_skills=focus)
    if "error" in res:
        return {"status": "error", "message": res["error"], "code": res.get("code")}
    latex = res["latex"]
    after = [dict(i, status="on_resume") if i["status"] == "on_resume" or skill_in_text(i["skill"], latex)
             else i for i in items]
    return {"status": "ok", "role": market["role"], "latex": latex, "warnings": res.get("warnings", []),
            "focus_requested": focus, "focus_applied": res.get("focus_applied", []),
            "focus_dropped": res.get("focus_dropped", []),
            "coverage_before": cov["coverage_pct"], "coverage_after": coverage_pct(after),
            "coverage_basis": f"top {len(items)} skills for {market['role']} in your scraped jobs",
            "missing": [i["skill"] for i in items if i["status"] == "missing"]}


LEARN_SYSTEM = (
    "You are a practical career coach. The candidate does NOT have the listed skills yet. Never claim or "
    "imply they have them and never suggest adding them to a resume before they are learned. Respond with "
    "one JSON object only."
)

LEARN_PROMPT = """Target role: {role}
Candidate background (their own data): {context}
Skills the market asks for that the candidate has no evidence of: {skills}

For each skill, give a short, realistic learning plan building on the candidate's background. JSON:
{{"plan": [{{"skill": "<one of the listed skills, verbatim>", "why": "<1 sentence: why the role needs it>",
  "steps": ["<concrete step>", "... 2-4 steps"], "proof": "<a small project or credential that would count as evidence>",
  "est_hours": <integer>}}]}}
Only include skills from the list. No URLs."""


def learning_plan(role: str, skills: list[str], llm=None) -> dict:
    role = (role or "").strip()[:MAX_ROLE_LEN]
    skills = [s.strip()[:60] for s in (skills or []) if isinstance(s, str) and s.strip()][:10]
    if not role or not skills:
        return {"status": "error", "message": "A role and at least one missing skill are required."}
    from user_settings import get_career_prompt_context
    if llm is None:
        from llm.client import call_cloud_llm as llm
    prompt = LEARN_PROMPT.format(role=role, context=(get_career_prompt_context() or "(not provided)")[:2000],
                                 skills=", ".join(skills))
    started = time.monotonic()
    try:
        raw = llm(prompt, system_prompt=LEARN_SYSTEM, max_tokens=1500, temperature=0.3)
    except Exception as e:
        return {"status": "error", "message": f"AI provider error: {str(e)[:200]}"}
    m = re.search(r"\{.*\}", raw or "", re.DOTALL)
    try:
        data = json.loads(m.group(0)) if m else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("plan"), list):
        return {"status": "error", "message": "Could not parse the AI learning plan. Try again."}
    allowed = {s.lower(): s for s in skills}
    plan = []
    for item in data["plan"]:
        if not isinstance(item, dict) or str(item.get("skill", "")).lower() not in allowed:
            continue
        steps = [str(x)[:300] for x in (item.get("steps") or []) if isinstance(x, (str, int, float))][:4]
        try:
            hours = max(0, min(500, int(item.get("est_hours") or 0)))
        except (TypeError, ValueError):
            hours = 0
        plan.append({"skill": allowed[str(item["skill"]).lower()], "why": str(item.get("why") or "")[:300],
                     "steps": steps, "proof": str(item.get("proof") or "")[:300], "est_hours": hours})
    return {"status": "ok", "role": role, "plan": plan, "never_added_to_resume": True,
            "latency_ms": int((time.monotonic() - started) * 1000)}


# ─── Live web refresh ───────────────────────────────────────────────────────

WEB_SYSTEM = ("You summarise labour-market web pages. Use only the provided page text. Every trend must cite "
              "the URL of the page it came from, chosen from the given list. Respond with JSON only.")


def web_trends(role: str, llm=None, research=None) -> dict:
    role = (role or "").strip()[:MAX_ROLE_LEN]
    if not role:
        return {"status": "error", "message": "Choose a role first."}
    if research is None:
        from services.agent_connectors import web_research as research
    year = _utcnow().year
    found = research(f"{role} in-demand skills {year}")
    if found.get("status") != "ok":
        return found
    pages = found["pages"]
    urls = {p["url"] for p in pages}
    if llm is None:
        from llm.client import call_cloud_llm as llm
    corpus = "\n\n".join(f"URL: {p['url']}\nTITLE: {p['title']}\nTEXT: {p['text'][:3000]}" for p in pages)
    prompt = (f"Role: {role}\n\nPAGES:\n{corpus}\n\nReturn {{\"trends\": [{{\"name\": \"...\", "
              f"\"summary\": \"1 sentence\", \"url\": \"<one of the page URLs>\"}}]}} with at most 8 trends.")
    try:
        raw = llm(prompt, system_prompt=WEB_SYSTEM, max_tokens=1200, temperature=0.2)
        m = re.search(r"\{.*\}", raw or "", re.DOTALL)
        data = json.loads(m.group(0)) if m else {}
    except Exception as e:
        return {"status": "error", "message": f"Could not summarise web results: {str(e)[:200]}"}
    trends = [{"name": str(t.get("name", ""))[:120], "summary": str(t.get("summary", ""))[:400], "url": t["url"]}
              for t in (data.get("trends") or []) if isinstance(t, dict) and t.get("url") in urls]
    return {"status": "ok", "role": role, "source": "web", "provider": found.get("provider"),
            "trends": trends, "sources": [{"url": p["url"], "title": p["title"]} for p in pages],
            "fetched_at": _utcnow().strftime("%Y-%m-%d %H:%M:%S")}
