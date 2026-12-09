"""Basic contact details extracted from a resume for the setup wizard."""

import json

from services import career_profile as cp

RESUME = """PRIYA SHARMA
Bengaluru, India | +91 98765 43210 | priya.sharma@example.com
linkedin.com/in/priya-sharma | github.com/priyas | priyasharma.dev

EXPERIENCE
Senior HR Generalist, Acme Retail  2019 - 2024
"""


def test_regex_contact_fields():
    c = cp.extract_contact(RESUME)
    assert c == {
        "email": "priya.sharma@example.com",
        "phone": "+91 98765 43210",
        "linkedin": "https://linkedin.com/in/priya-sharma",
        "github": "https://github.com/priyas",
        "website": "https://priyasharma.dev",
    }


def test_year_ranges_are_not_phones():
    assert "phone" not in cp.extract_contact("Jane Doe\n2019 - 2024  2015-2019\n")


def test_name_guess_title_cases_all_caps_header():
    assert cp._guess_name(RESUME) == "Priya Sharma"
    assert cp._guess_name("Curriculum Vitae\n123 Main St") == ""


def test_llm_path_returns_profile_suggestions_and_regex_wins():
    ai = {
        "target_roles": ["HR Business Partner"], "skills": {"recruiting": 5},
        "years_experience": 5, "current_employer": "Acme Retail",
        "contact": {"name": "Priya Sharma", "email": "wrong@typo.com", "phone": "",
                    "location": "Bengaluru, India", "current_title": "Senior HR Generalist",
                    "education": "MBA, XLRI", "website": ["not", "a", "string"]},
    }
    res = cp.suggest_from_resume(RESUME, llm=lambda *a, **k: json.dumps(ai))
    assert res["status"] == "ok" and res["method"] == "llm"
    p = res["profile_suggestions"]
    assert p["email"] == "priya.sharma@example.com"          # regex beats the AI
    assert p["name"] == "Priya Sharma"
    assert p["current_title"] == "Senior HR Generalist"
    assert p["employer"] == "Acme Retail"
    assert p["experience_years"] == 5
    assert p["website"] == "https://priyasharma.dev"          # bad AI value ignored
    assert "contact" not in res["suggestions"]
    assert res["saved"] is False


def test_heuristic_path_still_returns_contact(monkeypatch):
    monkeypatch.setattr(cp, "ai_configured", lambda: False)
    res = cp.suggest_from_resume(RESUME)
    assert res["status"] == "ok"
    assert res["profile_suggestions"]["email"] == "priya.sharma@example.com"
    assert res["profile_suggestions"]["name"] == "Priya Sharma"
