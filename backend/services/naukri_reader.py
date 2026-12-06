"""Naukri reader agent: reads each job's full description before applying and
decides — in ONE batched AI call per group of jobs — which are worth applying to.

Search cards only carry a title, company and a few tags, so the queue contains
mismatches (e.g. an "AI Engineer" title that is really SAP ABAP, or 8+ years).
The reader opens the job page (on the browser thread), extracts the description,
key skills and whether Apply is direct or on the company site, then judges fit.

Without an AI engine (or if the call fails) a rules judge decides: required years
vs the user's years, and overlap between the JD and the user's skills.
"""

from __future__ import annotations

import json
import random
import re
import time

READ_AHEAD = 6
MIN_RULE_SKILL_HITS = 3
JD_CHARS = 3500

_JD_JS = """() => {
  const pick = (sels) => { for (const s of sels) { const el = document.querySelector(s);
      if (el && el.innerText && el.innerText.trim().length > 40) return el.innerText.trim(); } return ''; };
  const chips = (sels) => { const out = []; for (const s of sels) document.querySelectorAll(s).forEach(e => {
      const t = (e.innerText || '').trim(); if (t && t.length < 40 && !out.includes(t)) out.push(t); }); return out.slice(0, 40); };
  return {
    header: pick(['[class*="jd-header"]', '[class*="jdHeader"]', '[class*="job-header"]']),
    desc: pick(['[class*="job-desc"]', '[class*="dang-inner-html"]', '[class*="JDC"]', '[class*="jd-container"]']),
    skills: chips(['[class*="key-skill"] a', '[class*="key-skill"] span', '[class*="keySkill"] a']),
    other: pick(['[class*="other-details"]', '[class*="otherDetails"]']),
  };
}"""


def read_job(page, job: dict) -> dict:
    """Runs on the browser thread. Returns {state} on a blocking page state, else
    {kind: direct|external|applied|none, jd}."""
    from services.auto_apply import NAUKRI_SEL, _naukri_page_state, _visible
    url = job.get("apply_url") or job.get("post_url", "")
    try:
        page.goto(url, timeout=30000, wait_until="domcontentloaded")
        time.sleep(random.uniform(2.5, 4.0))
        page.mouse.wheel(0, random.randint(400, 900))
        time.sleep(random.uniform(1.0, 2.0))
        state = _naukri_page_state(page)
        if state:
            return {"state": state}
        if _visible(page, NAUKRI_SEL["applied"]):
            return {"kind": "applied", "jd": ""}
        kind = "external" if _visible(page, NAUKRI_SEL["company_site"]) else \
               "direct" if _visible(page, NAUKRI_SEL["apply"]) else "none"
        info = page.evaluate(_JD_JS) or {}
        parts = [info.get("header", ""), info.get("desc", ""),
                 ("Key skills: " + ", ".join(info.get("skills") or [])) if info.get("skills") else "",
                 info.get("other", "")]
        jd = "\n".join(p for p in parts if p).strip()
        if len(jd) < 200:
            try:
                jd = page.inner_text("main")[:6000]
            except Exception:
                jd = jd or ""
        return {"kind": kind, "jd": jd[:6000]}
    except Exception as e:
        return {"kind": "none", "jd": "", "error": str(e)[:200]}


# ─── Judging ────────────────────────────────────────────────────────────────

_YEARS_RE = re.compile(r"(\d{1,2})\s*(?:-|to|–)\s*(\d{1,2})\s*(?:\+\s*)?(?:yrs?|years?)", re.I)
_MIN_YEARS_RE = re.compile(r"(?:minimum|min\.?|at least)\s*(\d{1,2})\s*\+?\s*(?:yrs?|years?)|(\d{1,2})\s*\+\s*(?:yrs?|years?)", re.I)


def required_years(text: str) -> int | None:
    m = _YEARS_RE.search(text or "")
    if m:
        return int(m.group(1))
    m = _MIN_YEARS_RE.search(text or "")
    if m:
        return int(m.group(1) or m.group(2))
    return None


def rules_judge(job: dict, jd: str, cp: dict) -> dict:
    years = cp.get("years_experience")
    text = f"{job.get('content') or ''}\n{jd}"
    need = required_years(text)
    if years is not None and need is not None and need > int(years) + 1:
        return {"apply": False, "fit": 2, "reason": f"asks for {need}+ years (you have {years})", "by": "rules"}
    low = text.lower()
    skills = [s for s in (cp.get("skills") or {}) if len(s) > 2]
    hits = [s for s in skills if re.search(r"(?<![a-z0-9])" + re.escape(s.lower()) + r"(?![a-z0-9])", low)]
    if len(hits) < MIN_RULE_SKILL_HITS:
        return {"apply": False, "fit": 3, "reason": f"only {len(hits)} of your skills appear in the JD", "by": "rules"}
    return {"apply": True, "fit": min(10, 4 + len(hits)), "reason": "matches " + ", ".join(hits[:5]), "by": "rules"}


JUDGE_PROMPT = """You screen jobs for one candidate before an automated tool applies on their behalf.
Applying to a bad fit wastes the candidate's limited daily applications and hurts their reputation
with recruiters, so be selective but not timid: apply when the candidate could realistically be shortlisted.

Say NO when: the core stack is different (e.g. SAP/ABAP, Salesforce, pure data entry, sales);
required years exceed the candidate's by 2+; it is clearly a non-engineering role; or it is an
internship/fresher role for an experienced candidate.

CANDIDATE:
{candidate}

JOBS:
{jobs}

Return ONLY a JSON array, one object per job:
[{{"id": "j1", "apply": true, "fit": 0-10, "reason": "<one short sentence>", "gaps": ["<missing must-have>", ...]}}]"""


def judge_jobs(items: list[dict], llm=None) -> list[dict]:
    """items: [{job, jd}] → one verdict each {apply, fit, reason, gaps, by}. One AI call."""
    from user_settings import get_career_profile, get_career_prompt_context
    cp = get_career_profile()
    verdicts = [rules_judge(it["job"], it["jd"], cp) for it in items]
    # Hard rule wins over the AI: never apply when years are clearly out of range.
    hard_no = [v["reason"].startswith("asks for") for v in verdicts]
    if llm is None:
        try:
            from llm.client import call_cloud_llm as llm
        except Exception:
            return verdicts
    blocks = []
    for i, it in enumerate(items):
        j = it["job"]
        blocks.append(f"### id=j{i + 1}\nTITLE: {j.get('role') or ''}\nCOMPANY: {j.get('company') or ''}\n"
                      f"CARD: {(j.get('content') or '')[:300]}\nDESCRIPTION:\n{(it['jd'] or '(not readable)')[:JD_CHARS]}")
    try:
        raw = llm(JUDGE_PROMPT.format(candidate=get_career_prompt_context(), jobs="\n\n".join(blocks)),
                  system_prompt="You are a precise job-fit screener. Output JSON only.",
                  max_tokens=300 * len(items) + 200, temperature=0.1)
        m = re.search(r"\[[\s\S]*\]", raw or "")
        data = json.loads(m.group(0)) if m else []
    except Exception:
        return verdicts
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict):
            continue
        mm = re.fullmatch(r"j(\d+)", str(d.get("id", "")).strip())
        idx = int(mm.group(1)) - 1 if mm else -1
        if not 0 <= idx < len(items) or hard_no[idx]:
            continue
        try:
            fit = max(0, min(10, int(d.get("fit", 0))))
        except (TypeError, ValueError):
            fit = 0
        verdicts[idx] = {"apply": bool(d.get("apply")), "fit": fit, "reason": str(d.get("reason") or "")[:200],
                         "gaps": [str(g)[:60] for g in (d.get("gaps") or [])][:5], "by": "ai"}
    return verdicts
