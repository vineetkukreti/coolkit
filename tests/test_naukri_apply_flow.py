"""Naukri Apply + chatbot drawer against a fake Naukri page in a real Chromium, plus SRP URL building.

Nothing touches naukri.com: the job URL is intercepted and served locally.
Run: pytest tests/test_naukri_apply_flow.py -v
"""

import pytest

pw = pytest.importorskip("playwright.sync_api")

from services import auto_apply as aa  # noqa: E402

JOB_URL = "https://www.naukri.com/job-listings-ai-engineer-acme-123"

# Two questions: a radio question, then a free-text one. Each send pushes the next bot message;
# after the last answer the drawer closes and a success banner appears.
PAGE = """<html><body style="height:3000px">
<button id="apply-button" onclick="document.getElementById('drawer').hidden=false">Apply</button>
<div id="drawer" class="chatbot_Drawer" hidden>
  <ul><li class="botItem" id="q">Are you willing to relocate to Pune?</li></ul>
  <div id="radios" class="ssrc__radio-btn-container" onclick="window.__a1=this.innerText">Yes</div>
  <div class="ssrc__radio-btn-container" onclick="window.__a1=this.innerText">No</div>
  <div class="chatbot_text" hidden id="tb"><div class="textArea" contenteditable="true" id="ta"></div></div>
  <div class="sendMsg" onclick="
     if (!window.__step) { window.__step = 1;
       document.querySelectorAll('.ssrc__radio-btn-container').forEach(e => e.remove());
       document.getElementById('tb').hidden = false;
       document.querySelector('ul').insertAdjacentHTML('beforeend', '<li class=&quot;botItem&quot;>What is your notice period?</li>');
     } else { window.__a2 = document.getElementById('ta').innerText;
       document.getElementById('drawer').remove();
       document.body.insertAdjacentHTML('beforeend', '<span>You have successfully applied</span>'); }">send</div>
</div></body></html>"""

QUOTA_PAGE = "<html><body>Your daily quota has been expired.<button id='apply-button'>Apply</button></body></html>"


@pytest.fixture
def browser_page(monkeypatch):
    monkeypatch.setattr(aa.time, "sleep", lambda *_: None)
    bank = {"are you willing to relocate to pune?": "Yes", "what is your notice period?": "30 days"}
    monkeypatch.setattr(aa, "_bank_lookup", lambda q, company: bank.get(q.strip().lower(), ""))
    monkeypatch.setattr(aa, "_get_known_answer", lambda q: "")
    monkeypatch.setattr(aa, "_llm_answer_question", lambda *a, **k: "")  # no network
    with pw.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium unavailable: {exc}")
        yield browser.new_page()
        browser.close()


def _serve(page, body):
    page.route(JOB_URL, lambda route: route.fulfill(status=200, content_type="text/html", body=body))


def test_apply_answers_chatbot_and_confirms(browser_page):
    _serve(browser_page, PAGE)
    job = {"post_url": JOB_URL, "company": "Acme", "role": "AI Engineer"}
    result = aa._naukri_apply(browser_page, job, strict=True)

    assert result["status"] == "applied", result
    assert browser_page.evaluate("window.__a1") == "Yes"
    assert browser_page.evaluate("window.__a2") == "30 days"
    assert [f["source"] for f in result["filled"]] == ["bank", "bank"]


def test_strict_mode_refuses_unknown_answer(browser_page, monkeypatch):
    monkeypatch.setattr(aa, "_bank_lookup", lambda q, company: "")
    _serve(browser_page, PAGE)
    result = aa._naukri_apply(browser_page, {"post_url": JOB_URL, "company": "Acme"}, strict=True)

    assert result["status"] == "failed"
    assert "Needs your answer" in result["error"]
    assert browser_page.evaluate("window.__a1") is None  # nothing was sent


def test_quota_message_stops_with_reason(browser_page):
    _serve(browser_page, QUOTA_PAGE)
    result = aa._naukri_apply(browser_page, {"post_url": JOB_URL}, strict=False)
    assert result["status"] == "failed" and result["reason"] == "quota"


def test_non_naukri_url_rejected():
    assert aa._naukri_apply(None, {"post_url": "https://example.com/x"}, strict=False)["status"] == "failed"
