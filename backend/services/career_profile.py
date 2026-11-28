"""Career profile service: read/update the per-user career profile and suggest
values from the user's resume via the shared LLM client.

Suggestions are NEVER saved automatically — the client shows them and the user
confirms via PUT /api/settings/career-profile.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import user_settings as us

MAX_RESUME_CHARS = 12000


def get_career_profile_response() -> dict:
    cp = us.get_career_profile()
    return {"status": "ok", "career_profile": us.public_career_profile(cp),
            **us.career_completeness(cp)}


def update_career_profile(updates: dict) -> dict:
    """Returns {"status": "ok", ...} or {"status": "error", "errors": [...]}."""
    try:
        cp = us.save_career_profile(updates)
    except ValueError as e:
        errors = e.args[0] if e.args and isinstance(e.args[0], list) else [str(e)]
        return {"status": "error", "message": "Invalid career profile", "errors": errors}
    return {"status": "ok", "message": "Career profile saved",
            "career_profile": us.public_career_profile(cp), **us.career_completeness(cp)}


# ─── Resume → suggestions ───────────────────────────────────────────────────

def _pdf_text(path: Path) -> str:
    try:
        import pypdf  # optional dependency
        reader = pypdf.PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    except ImportError:
        pass
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                             capture_output=True, timeout=30, check=False)
        return out.stdout.decode("utf-8", "ignore")
    return ""


def _resume_text() -> tuple[str, str]:
    """(text, error) for the current user's uploaded resume."""
    path = us.get_profile().get("resume_path") or ""
    if not path:
        return "", "No resume uploaded. Upload one in Settings or pass resume_text."
    p = Path(path)
    if not p.exists():
        return "", "Uploaded resume file not found. Please re-upload."
    text = _pdf_text(p) if p.suffix.lower() == ".pdf" else p.read_text("utf-8", "ignore")
    if not text.strip():
        return "", "Could not extract text from the resume (scanned PDF?). Paste the text instead."
    return text, ""


_PROMPT = """You help a job seeker set up their job-search profile. Read the resume below and
propose values for their career profile. The person may work in ANY field (e.g. HR,
sales, nursing, finance, engineering) — do not assume a technology or healthcare career.

Rules:
- Use only what the resume supports. Never invent skills, employers, years or industries.
- target_roles: 3-6 job titles this person is realistically qualified for next, based on their history.
- skills: up to 25 skills that appear in or are directly evidenced by the resume, weight 1-5
  (5 = core, used extensively; 1 = mentioned once).
- years_experience: total professional years as a number, or null if unclear.
- seniority: one of intern, entry, junior, mid, senior, lead, manager, director, executive, or "".
- domains: industries they have worked in (e.g. "retail", "hospital care", "SaaS").
- domain_keywords: 5-15 lowercase words that signal those industries in a job post.
- locations: cities/countries stated on the resume. languages: languages stated.
- headline: one line, e.g. "HR Generalist with 6 years in retail".
- summary: 2-3 sentences, factual.
- current_employer: their current employer if stated, else "".

Reply ONLY with JSON, no markdown:
{"target_roles": [], "skills": {}, "years_experience": null, "seniority": "", "domains": [],
 "domain_keywords": [], "locations": [], "languages": [], "headline": "", "summary": "",
 "current_employer": ""}

RESUME:
"""


def _parse_json(raw: str) -> dict | None:
    raw = (raw or "").strip()
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def suggest_from_resume(resume_text: str | None = None, llm=None) -> dict:
    """Ask the LLM for career-profile suggestions. Nothing is saved."""
    text = (resume_text or "").strip()
    if not text:
        text, err = _resume_text()
        if err:
            return {"status": "error", "message": err}
    if llm is None:
        from llm.client import call_cloud_llm as llm  # NVIDIA → Gemini fallback

    started = time.monotonic()
    try:
        raw = llm(_PROMPT + text[:MAX_RESUME_CHARS], max_tokens=1200, temperature=0.2)
    except Exception as e:  # provider errors, missing keys
        return {"status": "error", "message": f"AI provider error: {str(e)[:200]}"}
    latency_ms = int((time.monotonic() - started) * 1000)

    data = _parse_json(raw)
    if data is None:
        return {"status": "error", "message": "Could not parse AI response. Try again."}

    employer = data.pop("current_employer", "") or ""
    allowed = {k: v for k, v in data.items() if k in us.CAREER_FIELDS}
    clean, errors = us.validate_career_profile(allowed)
    # Drop invalid fields rather than failing the whole suggestion.
    for err in errors:
        clean.pop(err.split(":")[0].split(".")[0].strip(), None)
    if employer and isinstance(employer, str):
        clean["excluded_companies"] = [employer.strip()]
    try:
        from rich.console import Console
        Console().print(f"  [dim]career suggest: {len(clean)} fields, {latency_ms}ms[/]")
    except Exception:
        pass
    return {"status": "ok", "message": "Review these suggestions, then save.",
            "suggestions": clean, "dropped": errors, "latency_ms": latency_ms,
            "saved": False}
