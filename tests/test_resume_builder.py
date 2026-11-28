"""Resume Builder: LinkedIn parse, LaTeX escaping/validation, grounding, per-user isolation.

Browser and LLM are always mocked. Run: pytest tests/test_resume_builder.py -v
"""

import json
from datetime import datetime

import pytest

import db
from services import resume_builder as rb

SNAPSHOT = {
    "name": "Alice Example",
    "headline": "ML Engineer",
    "location": "Berlin, Germany",
    "about": "Builds clinical NLP systems.",
    "experience": [
        {"title": "ML Engineer", "company": "Acme Health & Co", "employment_type": "Full-time",
         "start": "Feb 2024", "end": "Present", "location": "Berlin",
         "bullets": ["Cut report time by 40% with an NLP pipeline", "Built FastAPI services"]},
        {"title": "Intern", "company": "Beta_Labs", "employment_type": "Internship",
         "start": "Jan 2023", "end": "Jun 2023", "location": "Remote", "bullets": ["Wrote Python tools"]},
    ],
    "education": [
        {"school": "Tech University", "degree": "M.Sc.", "field": "AI", "start": "Sep 2025", "end": "Sep 2027", "grade": ""},
        {"school": "Old College", "degree": "B.Sc.", "field": "CS", "start": "2019", "end": "2023", "grade": "8.4"},
    ],
    "projects": [{"name": "MedRAG", "start": "", "end": "", "description": "Hybrid RAG for clinicians",
                  "url": "medrag.example.com", "skills": ["Qdrant", "FastAPI"]}],
    "skills": ["Python", "FastAPI", "PyTorch", "Qdrant"],
    "profile_url": "https://www.linkedin.com/in/alice-example/",
}
PROFILE = {"name": "Alice Example", "email": "alice_x@example.com", "phone": "+49 1",
           "linkedin": "https://linkedin.com/in/SOMEONE-ELSE", "github": "github.com/alice",
           "achievements": ["2 IEEE papers", "Kaggle Expert"], "projects": [], "skills_summary": "Python, Docker"}


# ─── Escaping & validation ──────────────────────────────────────────────────

def test_latex_escape_all_specials():
    assert rb.latex_escape("R&D 50% $5 #1 a_b {x} ~ ^ \\") == (
        r"R\&D 50\% \$5 \#1 a\_b \{x\} \textasciitilde{} \textasciicircum{} \textbackslash{}")


def test_latex_escape_unicode_and_injection():
    assert rb.latex_escape("2020 \u2013 2022 \u2192 done \U0001F680") == r"2020 -- 2022 $\rightarrow$ done"
    # An attempt to inject a command is neutralised
    assert rb.latex_escape(r"\input{/etc/passwd}") == r"\textbackslash{}input\{/etc/passwd\}"


def test_validate_latex():
    ok_doc = "\\documentclass{article}\n\\begin{document}\nhi\n\\end{document}\n"
    assert rb.validate_latex(ok_doc) == (True, "")
    assert not rb.validate_latex("% comment\n" + ok_doc)[0]
    assert not rb.validate_latex("\\documentclass{article}\\begin{document}")[0]
    assert not rb.validate_latex("\\documentclass{article}\\begin{document}{\\end{document}")[0]
    assert rb.validate_latex("\\documentclass{article}\\begin{document}\\{\\end{document}")[0]  # escaped brace ok
    assert not rb.validate_latex("")[0]


def test_preamble_uses_only_standard_packages(tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "TEMPLATE_PATH", tmp_path / "missing.tex")
    pre = rb.load_preamble()
    assert pre.startswith(r"\documentclass")
    bad = tmp_path / "bad.tex"
    bad.write_text("\\documentclass{article}\\usepackage{fontspec}\\begin{document}\\end{document}")
    monkeypatch.setattr(rb, "TEMPLATE_PATH", bad)
    assert rb.load_preamble() == rb._DEFAULT_PREAMBLE


# ─── Parsing ────────────────────────────────────────────────────────────────

def test_parse_profile_sections_with_mock_llm():
    seen = {}

    def fake_llm(prompt, system, max_tokens, temperature):
        seen["prompt"] = prompt
        return "```json\n" + json.dumps({**SNAPSHOT, "skills": {"Lang": ["Python", "python"]}}) + "\n```"

    out = rb.parse_profile_sections({"profile": "Alice", "experience": "ML Engineer at Acme",
                                     "education": "Tech University", "projects": "", "skills": "Python"}, llm=fake_llm)
    assert "ML Engineer at Acme" in seen["prompt"] and "(empty)" in seen["prompt"]
    assert out["experience"][0]["company"] == "Acme Health & Co"
    assert out["education"][0]["end"] == "Sep 2027"
    assert out["skills"] == ["Python"]  # dict flattened + case-insensitive dedupe


def test_parse_rejects_garbage():
    with pytest.raises(ValueError):
        rb.parse_profile_sections({}, llm=lambda *a: "sorry, I can't")
    with pytest.raises(ValueError):
        rb.parse_profile_sections({}, llm=lambda *a: json.dumps({"skills": ["x"]}))


def test_scrape_uses_in_me_and_detail_subpages():
    visited = []

    def fake_run(fn, url, timeout=60):
        visited.append(url)
        resolved = "https://www.linkedin.com/in/alice-example/" if url == rb.ME_URL else url
        return {"url": resolved, "text": f"text for {url}"}

    out = rb.scrape_own_profile(run=fake_run)
    assert visited[0] == "https://www.linkedin.com/in/me/"
    assert visited[1:] == [f"https://www.linkedin.com/in/alice-example/details/{s}/" for s in rb.DETAIL_SECTIONS]
    assert out["profile_url"] == "https://www.linkedin.com/in/alice-example/"
    assert "details/education" in out["sections"]["education"]


def test_scrape_fails_when_me_does_not_resolve():
    with pytest.raises(RuntimeError):
        rb.scrape_own_profile(run=lambda fn, url, timeout=60: {"url": rb.ME_URL, "text": ""})


def test_scan_worker_end_to_end(tmp_data):
    def fake_run(fn, url, timeout=60):
        return {"url": "https://www.linkedin.com/in/alice-example/" if url == rb.ME_URL else url, "text": "x" * 200}

    rb._scan_worker("u1", run=fake_run, llm=lambda *a: json.dumps(SNAPSHOT))
    st = rb.get_scan_status("u1")
    assert st["status"] == "done", st
    snap = rb.get_latest_snapshot()
    assert snap["profile_url"] == "https://www.linkedin.com/in/alice-example/"
    assert snap["snapshot"]["experience"][1]["company"] == "Beta_Labs"


def test_scan_worker_browser_not_connected(tmp_data):
    def fake_run(fn, url, timeout=60):
        raise RuntimeError("browser_not_connected")
    rb._scan_worker("u2", run=fake_run, llm=lambda *a: "{}")
    st = rb.get_scan_status("u2")
    assert st["status"] == "error" and st["error_code"] == "browser_not_connected"


# ─── Rendering / grounding ──────────────────────────────────────────────────

PLAN = {
    "summary": "ML engineer shipping clinical NLP. Improved revenue by 300% at a unicorn.",
    "experience": [{"id": "E0", "bullets": ["Cut report time by 40% using NLP & FastAPI",
                                           "Grew users 10x"]},
                   {"id": "E9", "bullets": ["Invented employer"]}],
    "projects": [{"id": "P0", "bullets": ["Built hybrid RAG with Qdrant"]}, {"id": "P7", "bullets": ["fake"]}],
    "skills": {"ML": ["PyTorch", "Kubernetes"], "Backend": ["FastAPI", "Python"]},
    "achievements": ["A0", "A5"],
}


def test_render_is_grounded_escaped_and_valid():
    tex, warnings = rb.render_resume(SNAPSHOT, PROFILE, PLAN, today=datetime(2026, 11, 28))
    assert rb.validate_latex(tex) == (True, "")
    # Facts verbatim + escaped
    assert r"Acme Health \& Co" in tex and r"Beta\_Labs" in tex
    assert r"alice\_x@example.com" in tex
    # Invented metrics / ids / skills dropped
    assert "300" not in tex and "10x" not in tex and "Invented employer" not in tex and "fake" not in tex
    assert "Kubernetes" not in tex and "PyTorch" in tex
    assert r"Cut report time by 40\% using NLP \& FastAPI" in tex
    # Ongoing degree shows Expected; finished one does not
    assert "Sep 2025 -- Sep 2027 (Expected)" in tex
    assert "2019 -- 2023}" in tex
    # Own LinkedIn from the scan, never profile.json's linkedin
    assert "alice-example" in tex and "SOMEONE-ELSE" not in tex
    assert "2 IEEE papers" in tex
    assert any("unsupported number" in w for w in warnings)
    # Only standard packages
    for pkg in ("fontspec", "fontawesome", "inputenc{lua"):
        assert pkg not in tex


def test_education_dates():
    now = datetime(2026, 11, 28)
    assert rb.education_dates({"start": "2024", "end": ""}, now) == "2024 -- Expected"
    assert rb.education_dates({"start": "2024", "end": "Present"}, now) == "2024 -- Expected"
    assert rb.education_dates({"start": "2020", "end": "2024"}, now) == "2020 -- 2024"
    assert rb.education_dates({"start": "2026", "end": "Dec 2026"}, now) == "2026 -- Dec 2026 (Expected)"


def test_generate_resume_with_mock_llm(tmp_data):
    rb.save_snapshot(SNAPSHOT, {"experience": "Cut report time by 40%"}, SNAPSHOT["profile_url"])
    captured = {}

    def fake_llm(prompt, system, max_tokens, temperature):
        captured["prompt"] = prompt
        return json.dumps(PLAN)

    res = rb.generate_resume("AI/ML Engineer", "Need PyTorch & RAG", llm=fake_llm, profile=PROFILE)
    assert "error" not in res, res
    assert res["latex"].startswith(r"\documentclass") and r"\end{document}" in res["latex"]
    assert "Need PyTorch & RAG" in captured["prompt"] and "E0:" in captured["prompt"]


def test_generate_resume_errors(tmp_data):
    assert rb.generate_resume("FDE", llm=lambda *a: "{}", profile=PROFILE)["code"] == "no_snapshot"
    rb.save_snapshot(SNAPSHOT, {}, "")
    assert rb.generate_resume("FDE", llm=lambda *a: "nope", profile=PROFILE)["code"] == "llm_parse"


# ─── HTTP + isolation ───────────────────────────────────────────────────────

def test_scan_requires_browser(make_user, client, monkeypatch):
    from services import browser_service
    monkeypatch.setitem(browser_service.browser_state, "page", None)
    h, _ = make_user("rb-browser@example.com")
    r = client.post("/api/resume-builder/scan", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "browser_not_connected"


def test_snapshot_isolated_between_users(make_user, client):
    ha, ua = make_user("rb-a@example.com")
    hb, _ = make_user("rb-b@example.com")
    token = db.current_user_id.set(ua["id"])
    try:
        sid = rb.save_snapshot(SNAPSHOT, {}, SNAPSHOT["profile_url"])
    finally:
        db.current_user_id.reset(token)

    ra = client.get("/api/resume-builder/snapshot", headers=ha).json()
    assert ra["snapshot"]["name"] == "Alice Example"
    assert client.get("/api/resume-builder/snapshot", headers=hb).json()["snapshot"] is None
    # B cannot overwrite A's snapshot id
    r = client.put(f"/api/resume-builder/snapshot/{sid}", headers=hb, json={"snapshot": {"name": "Mallory"}})
    assert r.status_code == 404
    assert client.get("/api/resume-builder/snapshot", headers=ha).json()["snapshot"]["name"] == "Alice Example"
    # A can edit; profile_url is preserved
    r = client.put(f"/api/resume-builder/snapshot/{sid}", headers=ha,
                   json={"snapshot": {**SNAPSHOT, "headline": "Edited"}})
    assert r.status_code == 200
    got = client.get("/api/resume-builder/snapshot", headers=ha).json()
    assert got["snapshot"]["headline"] == "Edited" and got["snapshot"]["profile_url"].endswith("alice-example/")
