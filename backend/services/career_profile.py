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


def _resume_text() -> tuple[str, str, str]:
    """(text, error_code, error_message) for the current user's uploaded resume."""
    path = us.get_profile().get("resume_path") or ""
    if not path:
        return "", "resume_missing", "No resume uploaded. Upload one in Settings or pass resume_text."
    p = Path(path)
    if not p.exists():
        return "", "resume_missing", "Uploaded resume file not found. Please re-upload."
    try:
        text = _pdf_text(p) if p.suffix.lower() == ".pdf" else p.read_text("utf-8", "ignore")
    except Exception:  # noqa: BLE001 — corrupt PDF, pdftotext crash, etc.
        text = ""
    if not text.strip():
        return "", "resume_unreadable", ("Could not extract text from the resume (scanned or image-only PDF?). "
                                         "Paste the text instead.")
    return text, "", ""


def ai_configured() -> bool:
    """True if the current user can reach a cloud LLM (own key, or the legacy owner's .env)."""
    try:
        from services.agent_connectors import active_ai_engine
        if active_ai_engine():
            return True
    except Exception:
        pass
    return us.is_legacy_owner() or bool(us.get_ai_key("gemini") or us.get_ai_key("nvidia"))


AI_NOT_CONFIGURED_MESSAGE = "No AI model is set up. Add an AI key in Settings › AI models."


# ─── Basic contact details ─────────────────────────────────────────────────
# Saved to the user's profile (POST /api/settings/profile), not the career
# profile. Exact tokens (email, phone, links) come from regex, which is more
# reliable than an LLM; the AI fills name/title/location/education.

PROFILE_FIELDS = ("name", "email", "phone", "linkedin", "github", "website", "location",
                  "current_title", "employer", "experience_years", "education")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<![\w])(\+?\d[\d\s().-]{7,}\d)(?![\w])")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_%-]+/?", re.I)
_GITHUB_RE = re.compile(r"(?:https?://)?github\.com/[A-Za-z0-9-]+/?(?![\w/])", re.I)
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s|,;()<>]+", re.I)


def _https(url: str) -> str:
    url = url.strip().rstrip("/.,")
    return url if url.lower().startswith("http") else "https://" + url


def extract_contact(text: str) -> dict:
    """Regex pass for contact details. Only returns fields it found."""
    out: dict = {}
    head = (text or "")[:4000]  # contact block is at the top of a resume
    if m := _EMAIL_RE.search(head):
        out["email"] = m.group(0).strip(".")
    for m in _PHONE_RE.finditer(head):
        digits = re.sub(r"\D", "", m.group(1))
        if 10 <= len(digits) <= 15 and not re.fullmatch(r"(19|20)\d{2}\D*(19|20)\d{2}", m.group(1).strip()):
            out["phone"] = re.sub(r"\s+", " ", m.group(1)).strip()
            break
    if m := _LINKEDIN_RE.search(head):
        out["linkedin"] = _https(m.group(0))
    if m := _GITHUB_RE.search(head):
        out["github"] = _https(m.group(0))
    for m in _URL_RE.finditer(head):
        u = m.group(0).lower()
        if not any(d in u for d in ("linkedin.com", "github.com", "@")):
            out["website"] = _https(m.group(0))
            break
    if "website" not in out:
        # bare personal domain, e.g. "jane.dev" or "janedoe.in", on the contact lines
        for line in head.splitlines()[:8]:
            for tok in re.split(r"[\s|,;•·]+", line):
                if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.(com|in|dev|io|me|net|org|ai|co|xyz|app|site)", tok, re.I) \
                        and "@" not in tok and not tok.lower().startswith(("linkedin", "github")):
                    out["website"] = _https(tok)
                    break
            if "website" in out:
                break
    return out


def _guess_name(text: str) -> str:
    """First line that looks like a person's name (2-4 capitalised words, no digits)."""
    skip = {"resume", "curriculum", "vitae", "cv", "profile", "summary"}
    for line in (text or "").splitlines()[:5]:
        line = line.strip()
        words = line.split()
        if 2 <= len(words) <= 4 and not re.search(r"[\d@/|:]", line) \
                and all(w[:1].isupper() for w in words) and not skip & {w.lower() for w in words}:
            return line.title() if line.isupper() else line
    return ""


def _clean_profile_suggestions(ai: dict | None, text: str, career: dict | None = None,
                               employer: str = "") -> dict:
    """Merge AI contact fields with the regex pass; regex wins for exact tokens."""
    out: dict = {}
    for k, v in (ai or {}).items():
        if k not in PROFILE_FIELDS or v in (None, "", [], {}):
            continue
        if k == "experience_years":
            try:
                v = int(round(float(v)))
            except (TypeError, ValueError):
                continue
            if not 0 <= v <= 60:
                continue
        elif isinstance(v, str):
            v = v.strip()[:300]
        else:
            continue
        out[k] = v
    out.update(extract_contact(text))
    if "name" not in out and (guess := _guess_name(text)):
        out["name"] = guess
    if employer and "employer" not in out:
        out["employer"] = employer.strip()[:200]
    years = (career or {}).get("years_experience")
    if "experience_years" not in out and isinstance(years, (int, float)) and 0 <= years <= 60:
        out["experience_years"] = int(round(years))
    return out


def _heuristic_result(text: str, **extra) -> dict | None:
    from services.resume_heuristics import extract_suggestions
    raw = extract_suggestions(text)
    clean, errors = us.validate_career_profile(raw)
    contact = _clean_profile_suggestions(None, text, clean)
    if not clean and not contact:
        return None
    return {"status": "ok", "method": "heuristic",
            "message": "Suggested from keywords in your resume (no AI). Review and edit, then save.",
            "suggestions": clean, "profile_suggestions": contact,
            "dropped": errors, "latency_ms": 0, "saved": False, **extra}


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
- contact: details from the resume header, copied exactly; use "" when not present.
  name = full name; current_title = their most recent job title; location = their own
  city/country (not an employer's); education = highest degree and institution in one line,
  e.g. "M.Tech, BITS Pilani".

Reply ONLY with JSON, no markdown:
{"target_roles": [], "skills": {}, "years_experience": null, "seniority": "", "domains": [],
 "domain_keywords": [], "locations": [], "languages": [], "headline": "", "summary": "",
 "current_employer": "",
 "contact": {"name": "", "email": "", "phone": "", "linkedin": "", "github": "", "website": "",
             "location": "", "current_title": "", "education": ""}}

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
    """Career-profile suggestions from the resume. Nothing is saved.

    Uses the LLM when one is configured; otherwise (or if the provider fails)
    falls back to keyword heuristics and returns `method: "heuristic"`.
    Errors carry a `code`: resume_missing | resume_unreadable | ai_not_configured
    | ai_provider_error | ai_bad_response.
    """
    text = (resume_text or "").strip()
    if not text:
        text, code, err = _resume_text()
        if err:
            return {"status": "error", "code": code, "message": err}

    if llm is None and not ai_configured():
        res = _heuristic_result(text, ai_configured=False, notice=AI_NOT_CONFIGURED_MESSAGE)
        if res:
            return res
        return {"status": "error", "code": "ai_not_configured",
                "message": AI_NOT_CONFIGURED_MESSAGE + " We couldn't pick out roles or skills from "
                           "your resume without it — fill the profile in manually."}
    if llm is None:
        from llm.client import call_cloud_llm as llm  # NVIDIA → Gemini fallback

    started = time.monotonic()
    try:
        raw = llm(_PROMPT + text[:MAX_RESUME_CHARS], max_tokens=1600, temperature=0.2)
    except Exception as e:  # provider errors, invalid/expired keys
        msg = f"AI provider error: {str(e)[:200]}"
        res = _heuristic_result(text, ai_configured=True, notice=msg)
        if res:
            return res
        return {"status": "error", "code": "ai_provider_error", "message": msg}
    latency_ms = int((time.monotonic() - started) * 1000)

    data = _parse_json(raw)
    if data is None:
        return {"status": "error", "code": "ai_bad_response", "message": "Could not parse AI response. Try again."}

    employer = data.pop("current_employer", "") or ""
    contact_ai = data.pop("contact", None)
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
    return {"status": "ok", "method": "llm", "message": "Review these suggestions, then save.",
            "suggestions": clean,
            "profile_suggestions": _clean_profile_suggestions(
                contact_ai if isinstance(contact_ai, dict) else None, text, clean,
                employer if isinstance(employer, str) else ""),
            "dropped": errors, "latency_ms": latency_ms, "saved": False}
