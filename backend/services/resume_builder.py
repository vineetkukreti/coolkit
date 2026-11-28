"""Resume Builder — scan the user's own LinkedIn profile, then generate a grounded LaTeX resume.

Step 1 (scan): on the shared Playwright browser thread, open linkedin.com/in/me/ (which redirects
to the *logged-in* user's own profile) and its /details/{experience,education,projects,skills}/
subpages, grab the <main> text, and have the shared cloud LLM parse it into structured JSON.
The snapshot is stored in the per-user DB (`linkedin_snapshots`).

Step 2 (generate): the LLM only *selects and rephrases* — it returns a JSON plan that references
snapshot items by id. Employers, titles, dates and degrees are rendered verbatim from the snapshot
by this module, every string is LaTeX-escaped, and bullets/summary sentences containing numbers
that do not appear in the source material are dropped. The LLM never emits raw LaTeX.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from db import init_db

log = logging.getLogger("coolkit.resume_builder")

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_PATH = ROOT / "assets" / "resumes" / "fde" / "resume.tex"

ME_URL = "https://www.linkedin.com/in/me/"
DETAIL_SECTIONS = ["experience", "education", "projects", "skills"]
NAV_WAIT_S = 3.0
MAX_SECTION_CHARS = 8000

ROLE_PRESETS = {
    "Forward Deployed Engineer": (
        "customer-facing delivery: shipping production systems inside client environments, integrations, "
        "APIs, deployment, working directly with domain experts/stakeholders, owning problems end to end"
    ),
    "AI/ML Engineer": (
        "building, evaluating and deploying ML/LLM systems: RAG, model pipelines, evaluation, MLOps, "
        "data pipelines, measurable model quality"
    ),
    "Healthcare AI Engineer": (
        "clinical/healthcare AI: clinical data, EMR/EHR integration, clinician collaboration, safety, "
        "validation, privacy-aware data handling"
    ),
}
DEFAULT_ROLE = "Forward Deployed Engineer"


def role_options() -> tuple[list[str], str]:
    """(role choices, default) for the current user. The presets above are the
    legacy owner's; other users get their career-profile target roles."""
    from user_settings import get_career_profile
    cp = get_career_profile()
    if cp.get("_legacy"):
        return list(ROLE_PRESETS), DEFAULT_ROLE
    roles = list(cp.get("target_roles") or [])
    return roles, (roles[0] if roles else "")


# ───────────────────────────────────────────────
# LaTeX helpers
# ───────────────────────────────────────────────

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_UNICODE_MAP = {
    "\u2013": "--", "\u2014": "---", "\u2018": "'", "\u2019": "'", "\u201c": "``", "\u201d": "''",
    "\u2022": "-", "\u00b7": "-", "\u2026": "...", "\u00a0": " ", "\u2192": r"$\rightarrow$",
    "\u2248": r"$\sim$", "\u00d7": r"$\times$",
}


def latex_escape(text) -> str:
    """Escape LaTeX special characters (& % $ # _ { } ~ ^ \\) in untrusted text.

    Also maps common typographic Unicode to ASCII and drops characters pdflatex can't
    typeset without extra packages (emoji, arrows, CJK, ...).
    """
    if text is None:
        return ""
    s = str(text)
    out = []
    for ch in s:
        if ch in _UNICODE_MAP:
            out.append(_UNICODE_MAP[ch])  # values are already valid LaTeX
        elif ch in _LATEX_ESCAPES:
            out.append(_LATEX_ESCAPES[ch])
        elif ch in "\n\r\t":
            out.append(" ")
        elif ord(ch) < 32 or ord(ch) > 0x024F:
            continue
        else:
            out.append(ch)
    return re.sub(r" {2,}", " ", "".join(out)).strip()


def validate_latex(tex: str) -> tuple[bool, str]:
    """Basic structural validation of a generated LaTeX document."""
    if not isinstance(tex, str) or not tex.strip():
        return False, "empty document"
    if not tex.lstrip().startswith(r"\documentclass"):
        return False, r"document must start with \documentclass"
    if r"\begin{document}" not in tex:
        return False, r"missing \begin{document}"
    if r"\end{document}" not in tex:
        return False, r"missing \end{document}"
    if tex.index(r"\begin{document}") > tex.rindex(r"\end{document}"):
        return False, r"\end{document} appears before \begin{document}"
    # Unescaped brace balance (ignores \{ and \})
    depth = 0
    for m in re.finditer(r"(?<!\\)[{}]", tex):
        depth += 1 if m.group() == "{" else -1
        if depth < 0:
            return False, "unbalanced braces"
    if depth != 0:
        return False, "unbalanced braces"
    for env in ("itemize", "center"):
        if tex.count(rf"\begin{{{env}}}") != tex.count(rf"\end{{{env}}}"):
            return False, f"unbalanced {env} environment"
    return True, ""


_DEFAULT_PREAMBLE = r"""\documentclass[a4paper,10pt]{article}
\usepackage[margin=0.5in,top=0.4in,bottom=0.4in]{geometry}
\usepackage[hidelinks]{hyperref}
\usepackage{enumitem}
\usepackage{titlesec}
\usepackage{xcolor}

\definecolor{accent}{HTML}{1F3A5F}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\titleformat{\section}{\large\bfseries\color{accent}}{}{0em}{}[\vspace{-6pt}\rule{\linewidth}{0.5pt}]
\titlespacing{\section}{0pt}{5pt}{3pt}
\setlist[itemize]{leftmargin=1.2em,itemsep=1pt,topsep=2pt,parsep=0pt}

\newcommand{\role}[4]{\textbf{#1} \hfill #2\\ \textit{#3} \hfill \textit{#4}\vspace{1pt}}
\newcommand{\proj}[2]{\textbf{#1} \textbar\ \textit{#2}}
"""

_ALLOWED_PACKAGES = {"geometry", "hyperref", "enumitem", "titlesec", "xcolor"}


def load_preamble() -> str:
    """Preamble (everything before \\begin{document}) from the FDE style template.

    Falls back to a built-in Jake's-resume-style preamble if the template is missing,
    uses non-standard packages, or lacks the \\role / \\proj macros we render with.
    """
    try:
        src = TEMPLATE_PATH.read_text(encoding="utf-8")
        pre = src.split(r"\begin{document}", 1)[0]
        lines = [ln for ln in pre.splitlines() if not ln.lstrip().startswith("%")]
        pre = "\n".join(lines).strip() + "\n"
        pkgs = set()
        for m in re.finditer(r"\\usepackage(?:\[[^\]]*\])?\{([^}]*)\}", pre):
            pkgs.update(p.strip() for p in m.group(1).split(","))
        if (pre.startswith(r"\documentclass") and pkgs <= _ALLOWED_PACKAGES
                and r"\newcommand{\role}[4]" in pre and r"\newcommand{\proj}[2]" in pre):
            return pre
        log.warning("resume template preamble not usable; using built-in")
    except OSError:
        log.info("resume template %s missing; using built-in", TEMPLATE_PATH)
    return _DEFAULT_PREAMBLE


# ───────────────────────────────────────────────
# JSON helpers
# ───────────────────────────────────────────────

def _extract_json(text: str):
    if not text:
        raise ValueError("empty LLM response")
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.M)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in LLM response")
    return json.loads(t[start:end + 1])


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _str_list(v) -> list[str]:
    if isinstance(v, str):
        v = [x for x in re.split(r"[\n;]|,(?![^()]*\))", v)]
    if not isinstance(v, list):
        return []
    return [_s(x) for x in v if _s(x)]


def normalize_snapshot(data: dict) -> dict:
    """Coerce an LLM/user-provided profile dict into the canonical snapshot schema."""
    data = data if isinstance(data, dict) else {}

    def _items(key, fields, list_fields=()):
        out = []
        for it in data.get(key) or []:
            if not isinstance(it, dict):
                continue
            row = {f: _s(it.get(f)) for f in fields}
            for lf in list_fields:
                row[lf] = _str_list(it.get(lf))
            if any(row.values()):
                out.append(row)
        return out

    skills = data.get("skills") or []
    if isinstance(skills, dict):  # {"category": [..]}
        skills = [s for v in skills.values() for s in _str_list(v)]
    seen, uniq = set(), []
    for sk in _str_list(skills):
        if sk.lower() not in seen:
            seen.add(sk.lower())
            uniq.append(sk)

    return {
        "name": _s(data.get("name")),
        "headline": _s(data.get("headline")),
        "location": _s(data.get("location")),
        "about": _s(data.get("about")),
        "experience": _items("experience", ["title", "company", "employment_type", "start", "end", "location"], ["bullets"]),
        "education": _items("education", ["school", "degree", "field", "start", "end", "grade"]),
        "projects": _items("projects", ["name", "start", "end", "description", "url"], ["skills"]),
        "skills": uniq,
    }


# ───────────────────────────────────────────────
# Step 1: LinkedIn scan (browser thread)
# ───────────────────────────────────────────────

_scan_lock = threading.Lock()
_scan_states: dict = {}   # keyed by user id — never share progress across users


def _new_state() -> dict:
    return {"status": "idle", "step": "", "progress": 0, "total": 1 + len(DETAIL_SECTIONS) + 1,
            "error": None, "error_code": None, "snapshot_id": None, "started_at": None, "finished_at": None}


def get_scan_status(uid) -> dict:
    with _scan_lock:
        return dict(_scan_states.get(uid) or _new_state())


def _set_state(uid, **kw):
    with _scan_lock:
        st = _scan_states.setdefault(uid, _new_state())
        st.update(kw)


def _main_text(page) -> str:
    try:
        return page.inner_text("main", timeout=10000) or ""
    except Exception:
        try:
            return page.inner_text("body", timeout=5000) or ""
        except Exception:
            return ""


def _is_auth_wall(url: str) -> bool:
    return any(k in (url or "") for k in ("/login", "/authwall", "/checkpoint", "/uas/", "signup"))


def _do_open_and_read(url: str) -> dict:
    """Runs on the browser thread: navigate, wait, return {url, text}."""
    from services.browser_service import browser_state
    page = browser_state.get("page")
    if not page:
        raise RuntimeError("browser_not_connected")
    page.goto(url, timeout=30000, wait_until="domcontentloaded")
    time.sleep(NAV_WAIT_S)
    if _is_auth_wall(page.url):
        raise RuntimeError("not_logged_in")
    text = _main_text(page)
    # Detail lists (education especially) often hydrate late — give them one more chance.
    if len(text.strip()) < 120:
        time.sleep(NAV_WAIT_S)
        text = _main_text(page)
    return {"url": page.url, "text": text}


def _profile_base(url: str) -> str:
    m = re.search(r"(https://[^/]+/in/[^/?#]+)", url or "")
    return (m.group(1) + "/") if m else ""


def scrape_own_profile(run=None, on_step=None) -> dict:
    """Read the logged-in user's own profile pages. `run` executes a fn on the browser thread."""
    if run is None:
        from services.browser_service import _run_on_browser_thread as run
    on_step = on_step or (lambda *a: None)

    on_step("Opening your LinkedIn profile…")
    first = run(_do_open_and_read, ME_URL, timeout=60)
    base = _profile_base(first["url"])
    if not base or base.rstrip("/").endswith("/in/me"):
        raise RuntimeError("Could not resolve your own profile URL from linkedin.com/in/me — are you logged in?")
    sections = {"profile": first["text"][:MAX_SECTION_CHARS]}
    for name in DETAIL_SECTIONS:
        on_step(f"Reading {name}…")
        try:
            res = run(_do_open_and_read, f"{base}details/{name}/", timeout=60)
            sections[name] = res["text"][:MAX_SECTION_CHARS]
        except Exception as e:  # one missing section (e.g. no projects) must not kill the scan
            if str(e) in ("browser_not_connected", "not_logged_in"):
                raise
            log.warning("resume scan: section %s failed: %s", name, e)
            sections[name] = ""
    return {"profile_url": base, "sections": sections}


PARSE_SYSTEM = (
    "You convert raw text copied from a person's LinkedIn profile pages into JSON. "
    "Copy facts exactly as written; never invent, infer or embellish employers, titles, dates, "
    "degrees, grades or metrics. Use an empty string or empty list when something is absent. "
    "Respond with a single JSON object and nothing else."
)

PARSE_PROMPT = """Parse the LinkedIn page text below into this JSON schema:
{{
  "name": str, "headline": str, "location": str, "about": str,
  "experience": [{{"title": str, "company": str, "employment_type": str, "start": str, "end": str, "location": str, "bullets": [str]}}],
  "education": [{{"school": str, "degree": str, "field": str, "start": str, "end": str, "grade": str}}],
  "projects": [{{"name": str, "start": str, "end": str, "description": str, "url": str, "skills": [str]}}],
  "skills": [str]
}}
Rules:
- Dates as shown, e.g. "Feb 2024"; use "Present" for current roles. Ignore durations like "1 yr 2 mos".
- If one company lists several roles, emit one experience entry per role with the same company.
- bullets: split the role description into short factual bullet strings, keeping numbers verbatim.
- Ignore UI noise (buttons, "Show all", endorsements counts, "People also viewed", ads).

=== PROFILE ===
{profile}

=== EXPERIENCE ===
{experience}

=== EDUCATION ===
{education}

=== PROJECTS ===
{projects}

=== SKILLS ===
{skills}
"""


def _llm(prompt: str, system: str, max_tokens: int, temperature: float) -> str:
    from llm.client import call_cloud_llm
    t0 = time.time()
    out = call_cloud_llm(prompt, system_prompt=system, max_tokens=max_tokens, temperature=temperature)
    log.info("resume_builder LLM call: %.1fs, %d chars", time.time() - t0, len(out or ""))
    return out


def parse_profile_sections(sections: dict, llm=None) -> dict:
    """LLM-parse scraped section text into the snapshot schema. Raises ValueError on bad output."""
    llm = llm or _llm
    prompt = PARSE_PROMPT.format(**{k: (sections.get(k) or "(empty)") for k in ["profile", *DETAIL_SECTIONS]})
    raw = llm(prompt, PARSE_SYSTEM, 6000, 0.1)
    try:
        data = _extract_json(raw)
    except (ValueError, json.JSONDecodeError) as e:
        raise ValueError(f"AI returned unparseable profile JSON: {e}") from e
    snap = normalize_snapshot(data)
    if not (snap["experience"] or snap["education"] or snap["headline"]):
        raise ValueError("AI could not find any experience or education in the scanned pages")
    return snap


def _scan_worker(uid, run=None, llm=None):
    try:
        steps = {"n": 0}

        def on_step(msg):
            steps["n"] += 1
            _set_state(uid, step=msg, progress=steps["n"])

        scraped = scrape_own_profile(run=run, on_step=on_step)
        _set_state(uid, step="Parsing with AI…", progress=steps["n"] + 1)
        parsed = parse_profile_sections(scraped["sections"], llm=llm)
        parsed["profile_url"] = scraped["profile_url"]
        sid = save_snapshot(parsed, scraped["sections"], scraped["profile_url"])
        _set_state(uid, status="done", step="Done", progress=_new_state()["total"], snapshot_id=sid,
                   finished_at=datetime.now().isoformat(timespec="seconds"))
    except Exception as e:
        msg, code = str(e), "error"
        if msg == "browser_not_connected":
            code, msg = "browser_not_connected", "Browser not connected. Start the browser and log in to LinkedIn first."
        elif msg == "not_logged_in":
            code, msg = "not_logged_in", "LinkedIn is not logged in. Log in from the browser bar, then scan again."
        elif isinstance(e, TimeoutError):
            code = "timeout"
        log.exception("resume scan failed")
        _set_state(uid, status="error", error=msg, error_code=code,
                   finished_at=datetime.now().isoformat(timespec="seconds"))


def start_scan(uid) -> dict:
    """Kick off a background scan for user `uid`. Returns {status, message[, code]}."""
    from services.browser_service import browser_state
    if not browser_state.get("page") or not browser_state.get("running"):
        return {"status": "error", "code": "browser_not_connected",
                "message": "Browser not connected. Start the browser and log in to LinkedIn first."}
    with _scan_lock:
        st = _scan_states.get(uid)
        if st and st["status"] == "running":
            return {"status": "error", "code": "already_running", "message": "A scan is already running."}
        _scan_states[uid] = {**_new_state(), "status": "running", "step": "Starting…",
                             "started_at": datetime.now().isoformat(timespec="seconds")}
    from worker_ctx import run_with_user
    threading.Thread(target=run_with_user(uid, _scan_worker, uid), daemon=True, name="resume-scan").start()
    return {"status": "ok", "message": "Scan started"}


# ───────────────────────────────────────────────
# Snapshot storage (per-user DB via init_db / current_user_id)
# ───────────────────────────────────────────────

def save_snapshot(parsed: dict, raw_sections: dict | None, profile_url: str = "") -> int:
    conn = init_db()
    try:
        cur = conn.execute(
            "INSERT INTO linkedin_snapshots (profile_url, raw_json, parsed_json) VALUES (?, ?, ?)",
            (profile_url, json.dumps(raw_sections or {}), json.dumps(parsed)),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_latest_snapshot() -> dict | None:
    conn = init_db()
    try:
        row = conn.execute(
            "SELECT id, profile_url, raw_json, parsed_json, created_at, updated_at "
            "FROM linkedin_snapshots ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    if not row:
        return None
    parsed = json.loads(row["parsed_json"] or "{}")
    parsed.setdefault("profile_url", row["profile_url"] or "")
    return {"id": row["id"], "profile_url": row["profile_url"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "snapshot": parsed,
            "raw_sections": json.loads(row["raw_json"] or "{}")}


def update_snapshot(snapshot_id: int, parsed: dict) -> bool:
    snap = normalize_snapshot(parsed)
    snap["profile_url"] = _s(parsed.get("profile_url")) if isinstance(parsed, dict) else ""
    conn = init_db()
    try:
        cur = conn.execute(
            "UPDATE linkedin_snapshots SET parsed_json = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(snap), snapshot_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ───────────────────────────────────────────────
# Step 2: resume generation
# ───────────────────────────────────────────────

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _parse_date(s: str):
    s = (s or "").strip().lower()
    y = re.search(r"(19|20)\d{2}", s)
    if not y:
        return None
    m = re.search(r"[a-z]{3}", s)
    month = _MONTHS.get(m.group()[:3], 12) if m else 12
    return int(y.group()), month


def education_dates(ed: dict, today: datetime | None = None) -> str:
    """Date range for an education entry; ongoing degrees get an 'Expected' end date."""
    today = today or datetime.now()
    start, end = _s(ed.get("start")), _s(ed.get("end"))
    if "expected" in end.lower():
        end_txt = end
    elif not end or end.lower() in ("present", "current", "ongoing", "now"):
        end_txt = "Expected"
    else:
        pd = _parse_date(end)
        ongoing = pd is not None and (pd[0], pd[1]) > (today.year, today.month)
        end_txt = f"{end} (Expected)" if ongoing else end
    return f"{start} -- {end_txt}" if start else end_txt


_NUM_RE = re.compile(r"\d[\d,.]*")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUM_RE.findall(text or "") if n.rstrip(".,")}


def _grounded(text: str, corpus_nums: set[str]) -> bool:
    """True if every number in `text` also appears somewhere in the source material."""
    return _numbers(text) <= corpus_nums


def _candidate_projects(snapshot: dict, profile: dict) -> list[dict]:
    out, seen = [], set()
    for p in snapshot.get("projects") or []:
        if p.get("name") and p["name"].lower() not in seen:
            seen.add(p["name"].lower())
            out.append({"name": p["name"], "description": p.get("description", ""),
                        "skills": p.get("skills") or [], "url": p.get("url", "")})
    for p in profile.get("projects") or []:
        if isinstance(p, dict) and p.get("name") and p["name"].lower() not in seen:
            seen.add(p["name"].lower())
            out.append({"name": p["name"], "description": _s(p.get("description")),
                        "skills": _str_list(p.get("tech") or p.get("skills") or []), "url": _s(p.get("url"))})
    return out


GEN_SYSTEM = (
    "You are a precise resume editor. You select and rephrase facts from the candidate's own data to "
    "target a role. HARD RULES: never invent employers, titles, dates, degrees, projects, tools or metrics; "
    "only use numbers that appear verbatim in the source data; reference items only by the given ids; "
    "plain text only (no LaTeX, no markdown). Respond with one JSON object and nothing else."
)

GEN_PROMPT = """Target role: {role}
Role emphasis: {emphasis}
{jd_block}
Candidate source data (the ONLY facts you may use):
EXPERIENCE:
{experience}
PROJECTS:
{projects}
ACHIEVEMENTS:
{achievements}
SKILLS: {skills}
HEADLINE: {headline}
ABOUT: {about}

Write an ATS-friendly ONE-PAGE resume plan as JSON:
{{
  "summary": "2-3 sentences, first person implied, no pronouns",
  "experience": [{{"id": "E0", "bullets": ["..."]}}],
  "projects": [{{"id": "P0", "bullets": ["..."]}}],
  "skills": {{"Category name": ["skill", "..."]}},
  "achievements": ["A0", "A1"]
}}
Constraints: include every experience id in reverse-chronological order (most recent first); max 5 bullets for
the most recent role, max 3 for others; at most 3 projects with at most 2 bullets each; 3-4 skill categories using
only listed skills; bullets start with an action verb, under 30 words, keyword-aligned to the target role/JD
only where the source data supports it.
"""


def _fmt_items(prefix: str, items: list, fmt) -> str:
    return "\n".join(f"{prefix}{i}: {fmt(x)}" for i, x in enumerate(items)) or "(none)"


def build_generation_prompt(snapshot: dict, profile: dict, role: str, jd_text: str = "",
                            focus_skills: list[str] | None = None) -> str:
    projects = _candidate_projects(snapshot, profile)
    emphasis = ROLE_PRESETS.get(role, f"the responsibilities typical of a {role}")
    jd = (jd_text or "").strip()[:6000]
    return GEN_PROMPT.format(
        role=role, emphasis=emphasis,
        jd_block=f"\nJob description (for keyword alignment only — not a source of facts):\n{jd}\n" if jd else "",
        experience=_fmt_items("E", snapshot.get("experience") or [], lambda e: json.dumps(
            {k: e.get(k) for k in ("title", "company", "start", "end", "bullets")}, ensure_ascii=False)),
        projects=_fmt_items("P", projects, lambda p: json.dumps(p, ensure_ascii=False)),
        achievements=_fmt_items("A", [a for a in (profile.get("achievements") or []) if a], str),
        skills=", ".join(_skill_pool(snapshot, profile)) or "(none)",
        headline=snapshot.get("headline", ""), about=(snapshot.get("about") or "")[:1500],
    ) + (_FOCUS_BLOCK.format(skills=", ".join(focus_skills)) if focus_skills else "")


_FOCUS_BLOCK = """
Focus skills (already evidenced in the source data above): {skills}
Make sure each focus skill appears in the skills section and, where the source data supports it, in a relevant
bullet. Do not add any other skill that is not listed in SKILLS.
"""


def evidenced_focus_skills(snapshot: dict, profile: dict, raw_sections: dict | None,
                           focus_skills) -> tuple[list[str], list[str]]:
    """Split requested focus skills into (evidenced, dropped) against the user's own source data.

    A focus skill is only kept if it appears in the snapshot/profile corpus — the same
    rule render_resume uses for the skills section — so emphasis can never add a skill.
    """
    corpus_low = _source_corpus(snapshot, profile, raw_sections).lower()
    kept, dropped, seen = [], [], set()
    for s in _str_list(focus_skills)[:30]:
        s = s.strip()[:60]
        if not s or s.lower() in seen:
            continue
        seen.add(s.lower())
        (kept if s.lower() in corpus_low else dropped).append(s)
    return kept, dropped


def _skill_pool(snapshot: dict, profile: dict) -> list[str]:
    pool = list(snapshot.get("skills") or [])
    pool += [s for s in re.split(r"[,;|]", _s(profile.get("skills_summary"))) if s.strip()]
    seen, out = set(), []
    for s in pool:
        s = s.strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def _source_corpus(snapshot: dict, profile: dict, raw_sections: dict | None) -> str:
    parts = [json.dumps(snapshot, ensure_ascii=False), json.dumps(raw_sections or {}, ensure_ascii=False),
             json.dumps({k: profile.get(k) for k in ("achievements", "projects", "skills_summary",
                                                    "experience_years", "education", "certifications")},
                        ensure_ascii=False, default=str)]
    return "\n".join(parts)


def _id_index(ref, prefix: str, n: int):
    m = re.fullmatch(rf"{prefix}(\d+)", _s(ref).upper())
    if m and int(m.group(1)) < n:
        return int(m.group(1))
    return None


def render_resume(snapshot: dict, profile: dict, plan: dict, raw_sections: dict | None = None,
                  today: datetime | None = None) -> tuple[str, list[str]]:
    """Render the LaTeX document. Returns (tex, warnings). All text is escaped here."""
    plan = plan if isinstance(plan, dict) else {}
    warnings: list[str] = []
    corpus = _source_corpus(snapshot, profile, raw_sections)
    corpus_nums = _numbers(corpus)
    corpus_low = corpus.lower()
    E = latex_escape

    def keep(text: str, where: str) -> bool:
        if not _grounded(text, corpus_nums):
            warnings.append(f"Dropped {where} with unsupported number: {text[:80]}")
            return False
        return True

    # Header — identity from the user's profile, LinkedIn URL from the scanned (own) profile only.
    name = _s(profile.get("name")) or snapshot.get("name") or "Your Name"
    contact = []
    loc = snapshot.get("location") or _s(profile.get("location"))
    if loc:
        contact.append(E(loc))
    if _s(profile.get("phone")):
        contact.append(E(profile["phone"]))
    if _s(profile.get("email")):
        contact.append(rf"\href{{mailto:{E(profile['email'])}}}{{{E(profile['email'])}}}")
    for url in (snapshot.get("profile_url"), profile.get("github"), profile.get("website")):
        url = _s(url)
        if url:
            full = url if url.startswith("http") else f"https://{url}"
            shown = re.sub(r"^https?://(www\.)?", "", full).rstrip("/")
            contact.append(rf"\href{{{E(full)}}}{{{E(shown)}}}")

    body = [r"\begin{document}", "", r"\begin{center}", rf"  {{\LARGE\bfseries {E(name)}}}\\[3pt]",
            "  " + r" \,\textbar\, ".join(contact), r"\end{center}", ""]

    summary = _s(plan.get("summary"))
    if summary:
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", summary) if s and keep(s, "summary sentence")]
        if sentences:
            body += [r"\section{Summary}", E(" ".join(sentences)), ""]

    # Experience — facts verbatim from snapshot, bullets from plan (grounded) or snapshot fallback
    exps = snapshot.get("experience") or []
    planned = {}
    for item in plan.get("experience") or []:
        if isinstance(item, dict):
            idx = _id_index(item.get("id"), "E", len(exps))
            if idx is None:
                warnings.append(f"Ignored unknown experience id {item.get('id')!r}")
            elif idx not in planned:
                planned[idx] = _str_list(item.get("bullets"))
    order = list(planned) + [i for i in range(len(exps)) if i not in planned]
    if exps:
        body.append(r"\section{Experience}")
    for rank, i in enumerate(order):
        e = exps[i]
        limit = 5 if rank == 0 else 3
        bullets = [b for b in planned.get(i, []) if keep(b, "experience bullet")][:limit]
        if not bullets:
            bullets = [b for b in e.get("bullets") or []][:limit]
        dates = " -- ".join(x for x in (e.get("start"), e.get("end")) if x)
        where = " -- ".join(x for x in (e.get("company"), e.get("location")) if x)
        body.append(rf"\role{{{E(e.get('title'))}}}{{{E(dates)}}}{{{E(where)}}}{{{E(e.get('employment_type'))}}}")
        if bullets:
            body += [r"\begin{itemize}", *[rf"  \item {E(b)}" for b in bullets], r"\end{itemize}"]
        body.append("")

    # Projects — only ids from snapshot/profile candidates
    projects = _candidate_projects(snapshot, profile)
    proj_out = []
    for item in (plan.get("projects") or [])[:3]:
        if not isinstance(item, dict):
            continue
        idx = _id_index(item.get("id"), "P", len(projects))
        if idx is None:
            warnings.append(f"Ignored unknown project id {item.get('id')!r}")
            continue
        p = projects[idx]
        bullets = [b for b in _str_list(item.get("bullets")) if keep(b, "project bullet")][:2]
        if not bullets and p.get("description"):
            bullets = [p["description"]]
        line = rf"\proj{{{E(p['name'])}}}{{{E(', '.join(p.get('skills') or []))}}}"
        if p.get("url"):
            full = p["url"] if p["url"].startswith("http") else f"https://{p['url']}"
            line += rf" \hfill \href{{{E(full)}}}{{{E(re.sub(r'^https?://(www[.])?', '', full).rstrip('/'))}}}"
        proj_out += [line] + ([r"\begin{itemize}", *[rf"  \item {E(b)}" for b in bullets], r"\end{itemize}"]
                              if bullets else [])
    if proj_out:
        body += [r"\section{Projects}", *proj_out, ""]

    # Education — fully deterministic, with Expected end dates for ongoing degrees
    eds = snapshot.get("education") or []
    if eds:
        body.append(r"\section{Education}")
        for ed in eds:
            deg = ", ".join(x for x in (ed.get("degree"), ed.get("field")) if x)
            if ed.get("grade"):
                deg = f"{deg} -- {ed['grade']}" if deg else ed["grade"]
            body.append(rf"\role{{{E(ed.get('school'))}}}{{{E(education_dates(ed, today))}}}{{{E(deg)}}}{{}}")
        body.append("")

    # Skills — only skills that appear in the source material
    skills = plan.get("skills") if isinstance(plan.get("skills"), dict) else {}
    lines = []
    for cat, items in list(skills.items())[:4]:
        ok = [s for s in _str_list(items) if s.lower() in corpus_low]
        dropped = [s for s in _str_list(items) if s.lower() not in corpus_low]
        if dropped:
            warnings.append(f"Dropped skills not in your profile: {', '.join(dropped)}")
        if ok:
            lines.append(rf"\textbf{{{E(cat)}:}} {E(', '.join(ok))}")
    if not lines and _skill_pool(snapshot, profile):
        lines = [rf"\textbf{{Skills:}} {E(', '.join(_skill_pool(snapshot, profile)[:30]))}"]
    if lines:
        body += [r"\section{Skills}", "\\\\\n".join(lines), ""]

    # Achievements — chosen by id from profile achievements, verbatim
    achs = [a for a in (profile.get("achievements") or []) if a]
    picked = []
    for ref in plan.get("achievements") or []:
        idx = _id_index(ref, "A", len(achs))
        if idx is not None and idx not in picked:
            picked.append(idx)
    if picked:
        body += [r"\section{Achievements}", r" \,\textbullet\, ".join(E(achs[i]) for i in picked[:4]), ""]

    body.append(r"\end{document}")
    tex = load_preamble() + "\n" + "\n".join(body) + "\n"
    return tex, warnings


def generate_resume(role: str, jd_text: str = "", llm=None, profile: dict | None = None,
                    focus_skills: list[str] | None = None) -> dict:
    """Generate a LaTeX resume from the latest snapshot. Returns {latex, warnings, ...} or {error}.

    focus_skills: skills to emphasise. Only those evidenced in the snapshot/profile are used;
    the rest are returned in `focus_dropped` and never reach the prompt or the resume.
    """
    role = _s(role) or role_options()[1]
    if not role:
        return {"error": "Choose a target role (or add target roles to your career profile)."}
    if len(role) > 120:
        return {"error": "Target role is too long (max 120 characters)."}
    latest = get_latest_snapshot()
    if not latest:
        return {"error": "No LinkedIn snapshot yet — run Scan LinkedIn first.", "code": "no_snapshot"}
    snapshot = latest["snapshot"]
    if profile is None:
        from user_settings import get_profile
        profile = get_profile()
    llm = llm or _llm

    focus, focus_dropped = evidenced_focus_skills(snapshot, profile, latest.get("raw_sections"), focus_skills)
    prompt = build_generation_prompt(snapshot, profile, role, jd_text, focus_skills=focus)
    try:
        raw = llm(prompt, GEN_SYSTEM, 4000, 0.3)
    except Exception as e:
        return {"error": f"AI provider failed: {e}", "code": "llm_error"}
    try:
        plan = _extract_json(raw)
    except (ValueError, json.JSONDecodeError) as e:
        return {"error": f"AI returned an invalid resume plan: {e}", "code": "llm_parse"}

    tex, warnings = render_resume(snapshot, profile, plan, latest.get("raw_sections"))
    ok, why = validate_latex(tex)
    if not ok:
        return {"error": f"Generated LaTeX failed validation: {why}", "code": "invalid_latex"}
    return {"latex": tex, "warnings": warnings, "role": role, "snapshot_id": latest["id"],
            "focus_applied": focus, "focus_dropped": focus_dropped}
