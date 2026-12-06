"""Resume Tailor engine: keyword split, planning, fit loop, grounding, hooks."""
from pathlib import Path

import pytest

import db
from services import resume_tailor as rt

PRE = "\\documentclass{article}\n\\newcommand{\\role}[4]{#1 #2 #3 #4}\n"
BANK = {
    "file_name": "Jane_Doe_Resume",
    "preamble": PRE,
    "header": "Jane Doe -- {{HEADLINE}}",
    "headlines": [
        {"id": "fde", "text": "Forward Deployed AI", "when_title": ["forward deployed"]},
        {"id": "default", "text": "ML Engineer", "when_title": []},
    ],
    "summaries": [{"id": "a", "text": "Builds \\textbf{RAG} systems."},
                  {"id": "b", "text": "Runs Kubernetes and Docker in production."}],
    "skills": [{"group": "Ops", "items": ["Docker", "Kubernetes"]},
               {"group": "AI", "items": ["PyTorch", "RAG", "LangChain"]}],
    "experience": [{"title": "Engineer", "org": "Acme", "dates": "2024", "meta": "", "min_bullets": 1, "bullets": [
        {"id": "e1", "text": "Shipped a \\textbf{RAG} assistant used by 40 teams.", "tags": ["customer-facing"]},
        {"id": "e2", "text": "Ran Docker services on Kubernetes.", "tags": []},
        {"id": "e3", "text": "Wrote PyTorch training loops.", "tags": []},
    ]}],
    "projects": [{"title": "Side", "org": "", "dates": "", "meta": "", "min_bullets": 0, "bullets": [
        {"id": "p1", "text": "LangChain demo.", "tags": []}]}],
    "footer": "Education: BSc",
}


@pytest.fixture
def user(tmp_data, monkeypatch):
    tok = db.current_user_id.set(7)
    yield 7
    db.current_user_id.reset(tok)


def test_keywords_split_matched_and_missing():
    kw = rt.extract_keywords("We need RAG, Kubernetes and Terraform. LLM experience.", "AI Engineer", BANK)
    assert "rag" in kw["matched"] and "kubernetes" in kw["matched"]
    assert "terraform" in kw["missing"]
    assert "terraform" not in kw["matched"]


def test_plan_picks_headline_by_title_and_orders_skills():
    kw = rt.extract_keywords("Kubernetes Kubernetes Docker", "Forward Deployed Engineer", BANK)
    plan = rt.build_plan(BANK, kw, "Forward Deployed Engineer")
    assert plan["headline"] == "Forward Deployed AI"
    assert plan["skills"][0]["group"] == "Ops"
    assert plan["experience"][0]["bullets"][0]["id"] == "e2"
    assert plan["summary"].startswith("Runs Kubernetes")


def test_fit_loop_drops_lowest_bullets_until_one_page(user, monkeypatch):
    rt.save_bank(BANK)

    def fake_compile(tex, out_dir, stem, file_name="Resume"):
        n = tex.count("\\item")
        d = out_dir / stem; d.mkdir(parents=True, exist_ok=True)
        pdf = d / f"{file_name}.pdf"; pdf.write_text("x")
        return pdf, (1 if n <= 2 else 2), ""

    res = rt.tailor_resume("RAG and Docker", title="AI Engineer", company="Co", compile_fn=fake_compile)
    assert res["status"] == "ok" and res["fits"] and res["pages"] == 1
    assert res["bullets_dropped"] == 2
    assert res["file"].endswith("Jane_Doe_Resume.pdf")
    assert "pdf_path" in res


def test_rules_mode_compiles_real_pdf(user):
    if not __import__("shutil").which("pdflatex"):
        pytest.skip("pdflatex not installed")
    bank = dict(BANK, preamble="\\documentclass{article}\n\\usepackage{xcolor}\\usepackage{hyperref}\n"
                "\\definecolor{accent}{HTML}{1F4E79}\n\\newcommand{\\role}[4]{\\textbf{#1} #2 #3 #4\\par}\n")
    assert rt.save_bank(bank)["status"] == "ok"
    res = rt.tailor_resume("RAG Docker", title="AI Engineer", company="Co")
    assert res["status"] == "ok", res
    assert Path(res["pdf_path"]).is_file() and res["pages"] == 1


def test_grounding_rejects_new_numbers_and_unclaimed_tools():
    bank_text = rt._bank_text(BANK)
    orig = "Shipped a \\textbf{RAG} assistant used by 40 teams."
    assert rt.grounded_rewrite(orig, "Delivered a RAG assistant adopted by 40 teams.", bank_text)
    assert not rt.grounded_rewrite(orig, "Delivered a RAG assistant adopted by 400 teams.", bank_text)
    assert not rt.grounded_rewrite(orig, "Delivered a RAG assistant on Terraform for 40 teams.", bank_text)


def test_ai_mode_keeps_original_when_rewrite_is_ungrounded(user):
    kw = rt.extract_keywords("RAG", "AI Engineer", BANK)
    plan = rt.build_plan(BANK, kw, "AI Engineer")
    fake = lambda *a, **k: '{"summary": "", "bullets": {"e1": "Shipped a RAG assistant for 9000 teams.", "e3": "Wrote PyTorch training loops for RAG."}}'
    stats = rt.ai_rewrite(plan, BANK, "RAG", "AI Engineer", kw, llm=fake)
    texts = {b["id"]: b["text"] for b in plan["experience"][0]["bullets"]}
    assert "40 teams" in texts["e1"] and stats["rejected"] == 1
    assert stats["accepted"] == 1 and "RAG" in texts["e3"]


def test_bank_validation_blocks_shell_escape():
    bad = dict(BANK, footer="\\write18{rm -rf /}")
    assert rt.validate_bank(bad)


def test_auto_tailor_off_by_default(user):
    rt.save_bank(BANK)
    assert rt.tailored_resume_for_job({"role": "AI Engineer", "content": "RAG"}) == ""


def test_search_only_role_is_not_auto_applied(user, monkeypatch):
    import user_settings as us
    from services import auto_apply as aa
    monkeypatch.setattr(us, "career_completeness", lambda *a: {"profile_complete": True})
    us.save_career_profile({"target_roles": ["AI Engineer", "Data Analyst"], "no_apply_roles": ["Data Analyst"],
                            "skills": {"python": 5}, "locations": ["India"]})
    engine = aa.AutoApplyEngine.__new__(aa.AutoApplyEngine)
    engine._applied_urls = set()
    engine.conn = None
    monkeypatch.setattr(aa, "application_exists", lambda *a: False)
    monkeypatch.setattr(aa, "quota_remaining", lambda *a: 10)
    ok, why = engine.should_apply({"role": "Data Analyst", "company": "X", "post_url": "u", "content": "x"})
    assert not ok and why == "search-only-role"
    ok, why = engine.should_apply({"role": "AI Engineer / Data Analyst", "company": "X", "post_url": "u2", "content": "x"})
    assert why != "search-only-role"
