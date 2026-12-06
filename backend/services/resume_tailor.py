"""Resume Tailor: builds a job-specific resume from the user's own resume bank.

Design
------
The *bank* (per user, `user_settings["resume_bank"]`) holds everything the user
has ever put on a resume — headlines, summary variants, skill groups, roles with
all their bullets, projects — as LaTeX fragments plus a LaTeX preamble. Nothing
career-specific lives in this module.

Pipeline for one job:
  1. Keywords   — find which terms of the job description the user can honestly
                  claim (terms present anywhere in their bank) and which they can't
                  (known tech terms missing from the bank = gaps, never inserted).
  2. Plan       — score every bullet/summary/project/skill against the job, then
                  choose headline + summary, reorder skills (matches first), order
                  bullets within each role, order projects. Roles stay chronological.
  3. Rewrite    — optional ("ai" mode): the user's AI engine (coding-agent CLI or
                  API chain) rephrases selected bullets in the job's language. Each
                  rewrite must pass a grounding check (no new numbers, no tech terms
                  that aren't in the bank) or the original bullet is kept.
  4. Fit        — render LaTeX, compile with pdflatex, and drop the lowest-scoring
                  optional bullets until the PDF fits the page budget.
  5. Report     — matched / missing keywords, coverage %, what was changed.

"rules" mode needs no AI at all and takes ~1-3 s (one pdflatex run per fit step).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import user_settings as us

BANK_KEY = "resume_bank"
TAILOR_SETTINGS_KEY = "resume_tailor"
MAX_FIT_STEPS = 25
PDFLATEX_TIMEOUT_S = 60

# Generic tech vocabulary used to spot requirements the user does NOT have
# (shown as gaps, never added to the resume). Not career-specific.
TECH_VOCAB = [
    "python", "java", "scala", "go", "golang", "rust", "c++", "typescript", "javascript", "sql",
    "pytorch", "tensorflow", "jax", "keras", "scikit-learn", "xgboost", "lightgbm", "hugging face",
    "transformers", "llm", "llms", "large language models", "generative ai", "genai", "rag",
    "retrieval-augmented generation", "langchain", "langgraph", "llamaindex", "crewai", "autogen",
    "mcp", "ai agents", "agentic", "prompt engineering", "fine-tuning", "lora", "qlora", "rlhf",
    "dpo", "peft", "vllm", "tgi", "triton", "onnx", "tensorrt", "quantization", "distillation",
    "openai", "anthropic", "claude", "gemini", "llama", "mistral", "cohere", "bedrock",
    "vertex ai", "azure openai", "sagemaker", "azure ml", "aws", "azure", "gcp", "kubernetes",
    "docker", "terraform", "ci/cd", "github actions", "mlflow", "kubeflow", "airflow", "dagster",
    "spark", "databricks", "snowflake", "kafka", "redis", "postgresql", "mongodb", "elasticsearch",
    "opensearch", "neo4j", "cypher", "knowledge graph", "vector database", "qdrant", "pinecone",
    "weaviate", "milvus", "chroma", "pgvector", "faiss", "fastapi", "flask", "django", "react",
    "node.js", "microservices", "rest api", "graphql", "grpc", "mlops", "llmops", "model serving",
    "monitoring", "observability", "langfuse", "langsmith", "ragas", "deepeval", "evaluation",
    "a/b testing", "nlp", "computer vision", "ocr", "speech-to-text", "asr", "tts", "voice",
    "time series", "forecasting", "recommendation", "reinforcement learning", "deep learning",
    "machine learning", "statistics", "data pipelines", "etl", "feature store", "embeddings",
    "semantic search", "hipaa", "fhir", "hl7", "emr", "ehr", "clinical", "healthcare",
    "multi-tenant", "distributed systems", "linux", "git", "customer-facing", "stakeholder",
]

# Light synonym map so "LLM" in a JD matches "Large Language Models" in the bank.
SYNONYMS = {
    "llm": ["large language model", "llms"], "llms": ["llm", "large language model"],
    "large language models": ["llm", "llms"], "genai": ["generative ai"],
    "generative ai": ["genai"], "rag": ["retrieval-augmented generation"],
    "retrieval-augmented generation": ["rag"], "k8s": ["kubernetes"],
    "postgres": ["postgresql"], "postgresql": ["postgres"], "ml": ["machine learning"],
    "asr": ["speech-to-text"], "speech-to-text": ["asr", "transcri"],
    "ai agents": ["agent", "agentic"], "agentic": ["agent"], "golang": ["go"],
    "vector database": ["qdrant", "pinecone", "vector search", "vector databases"],
    "ehr": ["emr"], "emr": ["ehr"], "observability": ["langfuse", "tracing"],
    "evaluation": ["eval", "ragas", "deepeval"], "customer-facing": ["client", "customer"],
}


# ─── LaTeX helpers ──────────────────────────────────────────────────────────

_LINK_RE = re.compile(r"\\link\{[^{}]*\}\{([^{}]*)\}")
_HREF_RE = re.compile(r"\\href\{[^{}]*\}\{([^{}]*)\}")
_CMD_ARG_RE = re.compile(r"\\[a-zA-Z]+\*?\{([^{}]*)\}")
_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?")


def latex_to_plain(tex: str) -> str:
    s = tex or ""
    s = _LINK_RE.sub(r"\1", s)
    s = _HREF_RE.sub(r"\1", s)
    for _ in range(4):
        s2 = _CMD_ARG_RE.sub(r"\1", s)
        if s2 == s:
            break
        s = s2
    s = s.replace("\\&", "&").replace("\\%", "%").replace("\\$", "$").replace("\\#", "#").replace("\\_", "_")
    s = s.replace("\\textbar{}", "|").replace("--", "-").replace("~", " ").replace("\\,", " ")
    s = _CMD_RE.sub(" ", s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
        "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\^{}"}


def latex_escape(text: str) -> str:
    out = "".join(_ESC.get(ch, ch) for ch in (text or ""))
    return (out.replace("\u2013", "--").replace("\u2014", "---").replace("\u2019", "'")
               .replace("\u2018", "`").replace("\u201c", "``").replace("\u201d", "''")
               .replace("\u2192", r"$\rightarrow$").replace("\u2194", r"$\leftrightarrow$"))


# ─── Bank ───────────────────────────────────────────────────────────────────

def get_bank() -> dict | None:
    bank = us.get_setting(BANK_KEY)
    return bank if isinstance(bank, dict) else None


def validate_bank(bank: dict) -> list[str]:
    errs = []
    if not isinstance(bank, dict):
        return ["bank must be an object"]
    if not isinstance(bank.get("preamble"), str) or "\\documentclass" not in bank.get("preamble", ""):
        errs.append("preamble must be a LaTeX preamble starting with \\documentclass")
    if not isinstance(bank.get("header"), str) or not bank["header"].strip():
        errs.append("header (LaTeX) is required")
    for key in ("experience", "projects"):
        for i, item in enumerate(bank.get(key) or []):
            if not isinstance(item, dict) or not isinstance(item.get("bullets", []), list):
                errs.append(f"{key}[{i}] must be an object with a bullets list")
    if not isinstance(bank.get("skills", []), list):
        errs.append("skills must be a list of {group, items}")
    if "\\write18" in json.dumps(bank) or "\\input" in json.dumps(bank) or "\\include{" in json.dumps(bank):
        errs.append("bank may not contain \\write18, \\input or \\include")
    return errs


def save_bank(bank: dict) -> dict:
    errs = validate_bank(bank)
    if errs:
        return {"status": "error", "message": "; ".join(errs), "errors": errs}
    us.set_setting(BANK_KEY, bank)
    return {"status": "ok", "message": "Resume bank saved"}


def get_tailor_settings() -> dict:
    s = us.get_setting(TAILOR_SETTINGS_KEY)
    out = {"auto_tailor": False, "mode": "rules", "pages": 1}
    if isinstance(s, dict):
        out.update({k: s[k] for k in out if k in s})
    return out


def save_tailor_settings(updates: dict) -> dict:
    cur = get_tailor_settings()
    if "auto_tailor" in updates:
        cur["auto_tailor"] = bool(updates["auto_tailor"])
    if "mode" in updates:
        if updates["mode"] not in ("rules", "ai"):
            return {"status": "error", "message": "mode must be rules or ai"}
        cur["mode"] = updates["mode"]
    if "pages" in updates:
        if updates["pages"] not in (1, 2):
            return {"status": "error", "message": "pages must be 1 or 2"}
        cur["pages"] = updates["pages"]
    us.set_setting(TAILOR_SETTINGS_KEY, cur)
    return {"status": "ok", "settings": cur}


# ─── Keywords ───────────────────────────────────────────────────────────────

def _bank_text(bank: dict) -> str:
    parts = [bank.get("header", ""), *(h.get("text", "") for h in bank.get("headlines", [])),
             *(s.get("text", "") for s in bank.get("summaries", []))]
    for g in bank.get("skills", []):
        parts.append(g.get("group", "")); parts.extend(g.get("items", []))
    for sec in ("experience", "projects"):
        for item in bank.get(sec, []):
            parts += [item.get("title", ""), item.get("meta", "")]
            parts += [b.get("text", "") for b in item.get("bullets", [])]
            parts += [" ".join(b.get("tags", [])) for b in item.get("bullets", [])]
    parts.append(bank.get("footer", ""))
    return latex_to_plain(" ".join(parts)).lower()


def _has(term: str, text: str) -> bool:
    t = term.lower()
    if re.search(r"[a-z0-9]", t[:1] or "") and re.search(r"[a-z0-9]", t[-1:] or ""):
        return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text) is not None
    return t in text


def _claimable(term: str, bank_text: str) -> bool:
    return _has(term, bank_text) or any(_has(s, bank_text) for s in SYNONYMS.get(term, []))


def extract_keywords(jd_text: str, title: str, bank: dict, extra_vocab: list[str] | None = None) -> dict:
    """Weighted JD terms split into matched (claimable from the bank) and missing."""
    jd = (jd_text or "").lower()
    ttl = (title or "").lower()
    bank_text = _bank_text(bank)
    vocab = set(TECH_VOCAB)
    for g in bank.get("skills", []):
        vocab.update(i.lower() for i in g.get("items", []) if 2 <= len(i) <= 40)
    for sec in ("experience", "projects"):
        for item in bank.get(sec, []):
            for b in item.get("bullets", []):
                vocab.update(t.lower() for t in b.get("tags", []))
    vocab.update(v.lower() for v in (extra_vocab or []))
    weights: dict[str, float] = {}
    for term in vocab:
        clean = re.sub(r"\s*\(.*?\)", "", term).strip()
        if len(clean) < 2:
            continue
        hits = len(re.findall(r"(?<![a-z0-9])" + re.escape(clean) + r"(?![a-z0-9])", jd)) if re.match(r"[a-z0-9]", clean) else jd.count(clean)
        in_title = _has(clean, ttl)
        if hits or in_title:
            weights[clean] = min(hits, 4) + (3 if in_title else 0)
    matched = {t: w for t, w in weights.items() if _claimable(t, bank_text)}
    missing = {t: w for t, w in weights.items() if t not in matched and t in set(TECH_VOCAB)}
    return {"weights": weights, "matched": matched, "missing": missing}


def _score_text(tex: str, kw: dict[str, float]) -> tuple[float, list[str]]:
    plain = latex_to_plain(tex).lower()
    hit, score = [], 0.0
    for term, w in kw.items():
        if _has(term, plain) or any(_has(s, plain) for s in SYNONYMS.get(term, [])):
            hit.append(term); score += w
    return score, hit


# ─── Plan ───────────────────────────────────────────────────────────────────

def build_plan(bank: dict, kw: dict, title: str) -> dict:
    """Choose and order content for this job. Pure function (no I/O)."""
    m = kw["matched"]
    ttl = (title or "").lower()

    headline = None
    for h in bank.get("headlines", []):
        if any(_has(t.lower(), ttl) for t in h.get("when_title", [])):
            headline = h; break
    if headline is None:
        hs = bank.get("headlines", [])
        headline = max(hs, key=lambda h: _score_text(h.get("text", ""), m)[0]) if hs else {"text": ""}

    sums = bank.get("summaries", [])
    summary = max(sums, key=lambda s: _score_text(s.get("text", ""), m)[0]) if sums else {"text": ""}

    skills = []
    for g in bank.get("skills", []):
        items = list(g.get("items", []))
        scored = [(_score_text(i, m)[0], idx, i) for idx, i in enumerate(items)]
        hits = [i for s, _, i in sorted(scored, key=lambda x: (-x[0], x[1])) if s > 0]
        rest = [i for s, _, i in scored if s <= 0]
        skills.append({"group": g.get("group", ""), "items": hits + rest, "score": sum(s for s, _, _ in scored),
                       "keep": g.get("keep", True)})
    pinned_groups = [g for g in skills if g.get("keep") == "always"]
    others = sorted([g for g in skills if g.get("keep") != "always"], key=lambda g: -g["score"])
    skills = pinned_groups + others

    def plan_items(items):
        out = []
        for it in items:
            bl = []
            for idx, b in enumerate(it.get("bullets", [])):
                s, hit = _score_text(b.get("text", "") + " " + " ".join(b.get("tags", [])), m)
                bl.append({**b, "score": s + (100 if b.get("pin") else 0) - idx * 0.01, "hits": hit})
            bl.sort(key=lambda b: -b["score"])
            item_score = sum(b["score"] for b in bl if not b.get("pin")) + _score_text(it.get("title", "") + " " + it.get("meta", ""), m)[0]
            out.append({**it, "bullets": bl, "score": item_score})
        return out

    experience = plan_items(bank.get("experience", []))       # chronological order kept
    projects = sorted(plan_items(bank.get("projects", [])), key=lambda p: -p["score"] - (100 if p.get("pin") else 0))
    return {"headline": headline.get("text", ""), "summary": summary.get("text", ""), "skills": skills,
            "experience": experience, "projects": projects}


# ─── Render ─────────────────────────────────────────────────────────────────

def render_tex(bank: dict, plan: dict) -> str:
    out = [bank["preamble"].rstrip(), "", r"\begin{document}", ""]
    header = bank["header"].replace("{{HEADLINE}}", plan["headline"])
    out += [header, ""]
    if plan["summary"]:
        out += [r"\section{Summary}", plan["summary"], ""]
    if plan["skills"]:
        out.append(r"\section{Skills}")
        lines = [rf"\textbf{{\color{{accent}}{g['group']}:}} " + ", ".join(g["items"]) for g in plan["skills"] if g["items"]]
        out += ["\\\\\n".join(lines), ""]
    sections = [("experience", bank.get("experience_title", "Experience")),
                ("projects", bank.get("projects_title", "Projects"))]
    for key, sec_title in sections:
        items = [i for i in plan[key] if i.get("bullets") or i.get("always_show")]
        if not items and not (key == "experience" and bank.get("earlier")):
            continue
        out.append(rf"\section{{{sec_title}}}")
        for n, it in enumerate(items):
            if n:
                out.append(r"\vspace{1pt}")
            if it.get("title"):
                out.append(rf"\role{{{it['title']}}}{{{it.get('org', '')}}}{{{it.get('dates', '')}}}{{{it.get('meta', '')}}}")
            if it.get("bullets"):
                out.append(r"\begin{itemize}")
                out += [f"  \\item {b['text']}" for b in it["bullets"]]
                out.append(r"\end{itemize}")
        if key == "experience" and bank.get("earlier"):
            out += [r"\vspace{1pt}", bank["earlier"]]
        out.append("")
    if bank.get("footer"):
        out += [bank["footer"], ""]
    out.append(r"\end{document}")
    return "\n".join(out) + "\n"


def compile_pdf(tex: str, out_dir: Path, stem: str, file_name: str = "Resume") -> tuple[Path | None, int, str]:
    """Compile LaTeX → PDF at out_dir/stem/<file_name>.pdf (recruiters see a clean
    file name). Returns (pdf_path, pages, error)."""
    exe = shutil.which("pdflatex")
    if not exe:
        return None, 0, "pdflatex is not installed on this server"
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="coolkit-tailor-") as tmp:
        src = Path(tmp) / "resume.tex"
        src.write_text(tex, encoding="utf-8")
        try:
            res = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "resume.tex"],
                                 cwd=tmp, capture_output=True, text=True, timeout=PDFLATEX_TIMEOUT_S,
                                 stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return None, 0, "pdflatex timed out"
        pdf = Path(tmp) / "resume.pdf"
        if res.returncode != 0 or not pdf.exists():
            err = [l for l in (res.stdout or "").splitlines() if l.startswith("!")][:3]
            return None, 0, "LaTeX error: " + (" | ".join(err) or (res.stdout or "")[-300:])
        m = re.search(r"Output written on .*?\((\d+) pages?", res.stdout or "")
        pages = int(m.group(1)) if m else 0
        job_dir = out_dir / stem
        job_dir.mkdir(parents=True, exist_ok=True)
        dest = job_dir / f"{file_name}.pdf"
        shutil.copyfile(pdf, dest)
        (job_dir / "resume.tex").write_text(tex, encoding="utf-8")
        return dest, pages, ""


def _drop_one(plan: dict) -> bool:
    """Remove the single lowest-value optional bullet. False if nothing can go."""
    best = None
    for key in ("projects", "experience"):
        for it in plan[key]:
            min_keep = it.get("min_bullets", 1 if key == "experience" else 0)
            if len(it["bullets"]) <= min_keep:
                continue
            b = it["bullets"][-1]
            if b.get("pin"):
                continue
            cand = (b["score"] - (0.5 if key == "projects" else 0), key, it)
            if best is None or cand[0] < best[0]:
                best = cand
    if best is None:
        return False
    best[2]["bullets"].pop()
    return True


# ─── AI rewrite (optional) ──────────────────────────────────────────────────

_NUM_RE = re.compile(r"\d[\d,.]*\d|\d")


def _nums(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM_RE.findall(text)}


def grounded_rewrite(original_tex: str, new_plain: str, bank_text: str) -> bool:
    """A rewrite is accepted only if it adds no numbers and no unclaimable tech terms."""
    if not new_plain or len(new_plain) > 2 * len(latex_to_plain(original_tex)) + 80:
        return False
    if not _nums(new_plain) <= _nums(latex_to_plain(original_tex)):
        return False
    low = new_plain.lower()
    for term in TECH_VOCAB:
        if _has(term, low) and not _claimable(term, bank_text):
            return False
    return True


def _bold_terms(plain: str, terms: list[str]) -> str:
    tex = latex_escape(plain)
    for t in sorted(set(terms), key=len, reverse=True)[:6]:
        pat = re.compile(r"(?<![A-Za-z0-9\\{])(" + re.escape(latex_escape(t)) + r")(?![A-Za-z0-9])", re.I)
        tex = pat.sub(r"\\textbf{\1}", tex, count=1)
    return tex


AI_PROMPT = """You are tailoring a resume to one job. Rewrite the bullets below so they use the
job's own vocabulary where the facts genuinely match. Hard rules:
- Never add a number, metric, tool, technology, employer or claim that is not already in that bullet.
- Keep each bullet about the same length; plain text, no markdown, no LaTeX.
- If a bullet already fits, return it unchanged.
Return ONLY JSON: {{"summary": "<rewritten summary>", "bullets": {{"<id>": "<rewritten text>"}}}}

JOB TITLE: {title}
JOB DESCRIPTION (truncated):
{jd}

KEY JOB TERMS THE CANDIDATE HAS: {terms}

SUMMARY:
{summary}

BULLETS:
{bullets}
"""


def ai_rewrite(plan: dict, bank: dict, jd_text: str, title: str, kw: dict, llm=None) -> dict:
    """Rewrite summary + top bullets with the user's AI engine. Returns stats."""
    if llm is None:
        from llm.client import call_cloud_llm as llm
    targets = []
    for key in ("experience", "projects"):
        for it in plan[key]:
            for b in it["bullets"][:4]:
                # Bullets with links stay verbatim: a plain-text rewrite would drop the URL.
                if b.get("id") and not b.get("no_rewrite") and "\\link{" not in b["text"] and "\\href{" not in b["text"]:
                    targets.append(b)
    targets = targets[:12]
    terms = ", ".join(sorted(kw["matched"], key=lambda t: -kw["matched"][t])[:20])
    prompt = AI_PROMPT.format(
        title=title, jd=(jd_text or "")[:5000], terms=terms,
        summary=latex_to_plain(plan["summary"]),
        bullets="\n".join(f"[{b['id']}] {latex_to_plain(b['text'])}" for b in targets))
    stats = {"attempted": len(targets), "accepted": 0, "rejected": 0, "error": ""}
    try:
        raw = llm(prompt, system_prompt="You edit resumes truthfully. Output JSON only.", max_tokens=2500, temperature=0.3)
        m = re.search(r"\{[\s\S]*\}", raw or "")
        data = json.loads(m.group(0)) if m else {}
    except Exception as e:
        stats["error"] = str(e)[:200]
        return stats
    bank_text = _bank_text(bank)
    by_id = {b["id"]: b for b in targets}
    for bid, text in (data.get("bullets") or {}).items():
        b = by_id.get(bid)
        if not b or not isinstance(text, str):
            continue
        if latex_to_plain(b["text"]).strip() == text.strip():
            continue
        if grounded_rewrite(b["text"], text.strip(), bank_text):
            b["original"] = b["text"]
            b["text"] = _bold_terms(text.strip(), list(kw["matched"]))
            stats["accepted"] += 1
        else:
            stats["rejected"] += 1
    new_sum = data.get("summary")
    if isinstance(new_sum, str) and new_sum.strip() and grounded_rewrite(plan["summary"], new_sum.strip(), bank_text):
        plan["summary"] = _bold_terms(new_sum.strip(), list(kw["matched"])[:3])
        stats["summary_rewritten"] = True
    return stats


# ─── Public entry point ─────────────────────────────────────────────────────

def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")[:40] or "job"


def output_dir() -> Path:
    import db
    uid = db.current_user_id.get()
    base = db.USERS_DIR / str(uid) if uid is not None else Path("data")
    return (base / "tailored").resolve()


def tailor_resume(jd_text: str, title: str = "", company: str = "", mode: str = "rules",
                  pages: int = 1, llm=None, compile_fn=compile_pdf) -> dict:
    bank = get_bank()
    if not bank:
        return {"status": "error", "message": "No resume bank yet. Add your resume in Resume Tailor first."}
    if mode not in ("rules", "ai"):
        return {"status": "error", "message": "mode must be rules or ai"}
    if not (jd_text or title):
        return {"status": "error", "message": "Give a job description or at least a job title."}
    kw = extract_keywords(jd_text, title, bank, extra_vocab=list(us.get_career_profile().get("skills", {}) or {}))
    plan = build_plan(copy.deepcopy(bank), kw, title)
    ai_stats = None
    if mode == "ai":
        ai_stats = ai_rewrite(plan, bank, jd_text, title, kw, llm=llm)

    digest = hashlib.sha1(f"{title}|{company}|{jd_text}|{mode}|{pages}".encode()).hexdigest()[:8]
    stem = f"{_slug(company)}_{_slug(title)}_{digest}"
    dropped = 0
    pdf, n_pages, err = None, 0, ""
    for _ in range(MAX_FIT_STEPS):
        pdf, n_pages, err = compile_fn(render_tex(bank, plan), output_dir(), stem,
                                       _slug(bank.get("file_name") or "Resume"))
        if err or n_pages <= pages:
            break
        if not _drop_one(plan):
            break
        dropped += 1
    if err:
        return {"status": "error", "message": err}

    total = sum(kw["weights"].values()) or 1
    got = sum(kw["matched"].values())
    return {
        "status": "ok",
        "pdf_path": str(pdf),
        "file": f"{stem}/{pdf.name}" if pdf else "",
        "pages": n_pages,
        "fits": n_pages <= pages,
        "mode": mode,
        "headline": latex_to_plain(plan["headline"]),
        "matched_keywords": sorted(kw["matched"], key=lambda t: -kw["matched"][t]),
        "missing_keywords": sorted(kw["missing"], key=lambda t: -kw["missing"][t]),
        "coverage": round(100 * got / total),
        "bullets_dropped": dropped,
        "skills_order": [g["group"] for g in plan["skills"]],
        "projects_order": [latex_to_plain(p.get("title", "")) for p in plan["projects"] if p["bullets"]],
        "ai": ai_stats,
    }


def tailored_resume_for_job(job: dict) -> str:
    """Hook for auto-apply: a tailored PDF path if the user enabled auto-tailoring, else ""."""
    try:
        st = get_tailor_settings()
        if not st["auto_tailor"] or not get_bank():
            return ""
        jd = " ".join(str(job.get(k) or "") for k in ("full_content", "content", "desc", "description"))
        res = tailor_resume(jd, title=job.get("role") or job.get("title") or "",
                            company=job.get("company") or "", mode=st["mode"], pages=st["pages"])
        return res.get("pdf_path", "") if res.get("status") == "ok" and res.get("fits") else ""
    except Exception:
        return ""
