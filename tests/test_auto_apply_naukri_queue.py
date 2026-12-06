"""Naukri jobs must stay queued when they can't be applied (no browser, blocked, needs answer)."""
import sys
sys.path.insert(0, "backend")

from services import auto_apply as aa


def _engine(page=None, may=True, channels=None):
    e = aa.AutoApplyEngine.__new__(aa.AutoApplyEngine)
    e.channels = set(channels) if channels is not None else None
    e.conn, e.page, e._may_use_browser = None, page, may
    e._applied_urls, e._platform_counts, e._naukri_blocked = set(), {}, ""
    return e


JOB = {"post_url": "https://www.naukri.com/job-listings-x-1", "email": "hr@x.com", "role": "AI Eng", "company": "X"}


def test_naukri_held_without_browser_even_if_email_present():
    assert _engine(page=None)._determine_method(dict(JOB)) == "hold"


def test_naukri_held_when_blocked():
    e = _engine(page=object()); e._naukri_blocked = "quota"
    assert e._determine_method(dict(JOB)) == "hold"


def test_naukri_used_when_browser_ready():
    assert _engine(page=object())._determine_method(dict(JOB)) == "naukri_apply"


def test_retryable_naukri_failure_is_not_logged(monkeypatch):
    e = _engine(page=object())
    logged = []
    monkeypatch.setattr(aa, "log_application", lambda *a, **k: logged.append(k))
    monkeypatch.setattr(aa.time, "sleep", lambda s: None)
    monkeypatch.setattr(e, "_naukri_apply", lambda job: {"status": "failed", "method": "naukri_apply",
                                                         "error": "Needs your answer", "retry": True})
    r = e.apply_one(dict(JOB))
    assert r["retry"] and logged == []


def test_external_naukri_failure_is_logged(monkeypatch):
    e = _engine(page=object())
    logged = []
    monkeypatch.setattr(aa, "log_application", lambda *a, **k: logged.append(k))
    monkeypatch.setattr(aa.time, "sleep", lambda s: None)
    monkeypatch.setattr(e, "_naukri_apply", lambda job: {"status": "failed", "method": "naukri_apply",
                                                         "error": "Apply is on the company site", "retry": False})
    e.apply_one(dict(JOB))
    assert len(logged) == 1


def test_disabled_channels_hold_jobs():
    e = _engine(page=object(), channels={"naukri"})
    assert e._determine_method(dict(JOB)) == "naukri_apply"
    li = {"post_url": "https://www.linkedin.com/jobs/view/1", "role": "x", "company": "y"}
    assert e._determine_method(li) == "hold"
    mail = {"post_url": "https://example.com/job", "email": "hr@y.com"}
    assert e._determine_method(mail) == "hold"  # no cold emails unless enabled


def test_no_parallel_lane_when_only_naukri_jobs():
    e = _engine(page=object())
    e._shared = None
    assert e._start_naukri_lane([dict(JOB)], 5) is None  # nothing to run alongside


def test_no_parallel_lane_without_browser():
    e = _engine(page=None, may=False)
    li = {"post_url": "https://www.linkedin.com/jobs/view/1"}
    assert e._start_naukri_lane([dict(JOB), li], 5) is None
