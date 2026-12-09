"""Setup wizard: LinkedIn / Naukri login status from cookies."""

import time

from services import browser_service as bs

FUTURE, PAST = time.time() + 86400, time.time() - 86400


def test_logged_in_from_cookies():
    rows = [(".www.linkedin.com", "li_at", FUTURE), (".naukri.com", "nauk_rt", FUTURE)]
    assert bs._logged_in_from_cookies(rows) == {"linkedin": True, "naukri": True}


def test_expired_wrong_domain_and_unrelated_cookies_dont_count():
    rows = [(".linkedin.com", "li_at", PAST), (".evil-naukri.com.example", "nauk_rt", FUTURE),
            (".naukri.com", "_ga", FUTURE), (".linkedin.com", "bcookie", FUTURE)]
    assert bs._logged_in_from_cookies(rows) == {"linkedin": False, "naukri": False}


def test_session_cookie_counts():
    assert bs._logged_in_from_cookies([(".naukri.com", "nauk_at", 0)])["naukri"] is True


def test_status_when_browser_stopped_reads_profile(monkeypatch):
    monkeypatch.setitem(bs.browser_state, "running", False)
    monkeypatch.setattr(bs, "_profile_cookie_rows", lambda: [(".linkedin.com", "li_at", FUTURE)])
    s = bs.job_site_status()
    assert s["linkedin"] == {"label": "LinkedIn", "logged_in": True}
    assert s["naukri"]["logged_in"] is False


def test_status_never_raises(monkeypatch):
    monkeypatch.setitem(bs.browser_state, "running", False)
    monkeypatch.setattr(bs, "_profile_cookie_rows", lambda: (_ for _ in ()).throw(OSError("locked")))
    assert bs.job_site_status()["naukri"]["logged_in"] is False
