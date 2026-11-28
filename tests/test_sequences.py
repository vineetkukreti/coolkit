"""Outreach sequences: guardrails, step scheduling, stop-on-reply, review queue,
per-user isolation; plus Insights funnel math. No real email is sent (send_fn is mocked).

Run: pytest tests/test_sequences.py -v
"""

from datetime import datetime

import pytest

import db
from services import sequences as seq
from services.insights_overview import compute_funnel, collect_opportunities, get_overview

# 2026-11-25 is a Wednesday. Times are naive UTC.
WED_10 = datetime(2026, 11, 25, 10, 0, 0)
WED_20 = datetime(2026, 11, 25, 20, 0, 0)
SAT_10 = datetime(2026, 11, 28, 10, 0, 0)

G = {"daily_cap": 3, "window_start": "09:00", "window_end": "17:00", "timezone": "UTC",
     "skip_weekends": True, "employer_domain": "myemployer.test"}


@pytest.fixture
def conn(tmp_data):
    token = db.current_user_id.set(4242)  # not the legacy owner: blank profile
    c = db.init_db()
    seq.ensure_tables(c)
    yield c
    c.close()
    db.current_user_id.reset(token)


class FakeSend:
    def __init__(self):
        self.calls = []

    def __call__(self, to, subject, body):
        self.calls.append((to, subject, body))
        return {"status": "sent"}


# ─── Guardrails ─────────────────────────────────────────────────────────────

def test_guardrail_allows_inside_window(conn):
    assert seq.check_guardrails(conn, "a@acme.test", WED_10, G)["ok"]


def test_guardrail_daily_cap(conn):
    for i in range(3):
        conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at) VALUES (?, 'sent', ?)",
                     (f"x{i}@acme.test", "2026-11-25 09:30:00"))
    # A send from the previous day does not count toward today.
    conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at) VALUES ('y@acme.test', 'sent', '2026-11-24 12:00:00')")
    conn.commit()
    r = seq.check_guardrails(conn, "new@acme.test", WED_10, G)
    assert not r["ok"] and r["code"] == "daily_cap" and r["retryable"]
    assert seq.check_guardrails(conn, "new@acme.test", WED_10, {**G, "daily_cap": 4})["ok"]


def test_guardrail_sending_window_and_timezone(conn):
    r = seq.check_guardrails(conn, "a@acme.test", WED_20, G)
    assert r["code"] == "outside_window" and r["retryable"]
    # 20:00 UTC is 15:00 in New York (EST, UTC-5 in November): inside the window.
    assert seq.check_guardrails(conn, "a@acme.test", WED_20, {**G, "timezone": "America/New_York"})["ok"]


def test_guardrail_skip_weekends(conn):
    assert seq.check_guardrails(conn, "a@acme.test", SAT_10, G)["code"] == "weekend"
    assert seq.check_guardrails(conn, "a@acme.test", SAT_10, {**G, "skip_weekends": False})["ok"]


def test_guardrail_blocks_own_employer_domain(conn):
    for email in ("boss@myemployer.test", "hr@eu.myemployer.test"):
        r = seq.check_guardrails(conn, email, WED_10, G)
        assert r["code"] == "own_domain" and not r["retryable"]
    assert seq.check_guardrails(conn, "a@notmyemployer.test", WED_10, G)["ok"]


def test_guardrail_suppression_email_domain_and_bounce(conn):
    seq.add_suppression(conn, "nope@acme.test", "unsubscribe")
    seq.add_suppression(conn, "blocked.test", "manual")
    assert seq.check_guardrails(conn, "nope@acme.test", WED_10, G)["code"] == "suppressed"
    assert seq.check_guardrails(conn, "anyone@blocked.test", WED_10, G)["code"] == "suppressed"
    conn.execute("INSERT INTO email_outreach (recipient_email, status, error_type) VALUES ('gone@acme.test', 'failed', 'bounced')")
    conn.commit()
    assert seq.check_guardrails(conn, "gone@acme.test", WED_10, G)["code"] == "suppressed"
    assert seq.check_guardrails(conn, "ok@acme.test", WED_10, G)["ok"]


def test_save_guardrails_validates(conn):
    assert seq.save_guardrails({"daily_cap": 0})["status"] == "error"
    assert seq.save_guardrails({"timezone": "Mars/Base"})["status"] == "error"
    assert seq.save_guardrails({"window_start": "18:00", "window_end": "09:00"})["status"] == "error"
    ok = seq.save_guardrails({"daily_cap": 15, "timezone": "Europe/London"})
    assert ok["status"] == "ok" and ok["guardrails"]["daily_cap"] == 15


# ─── Scheduling ─────────────────────────────────────────────────────────────

def _make_sequence(conn, auto_send=False):
    seq.seed_sequences(conn)
    sid = conn.execute("SELECT id FROM outreach_sequences WHERE seed_key = 'hiring_manager_cold'").fetchone()[0]
    res = seq.update_sequence(conn, sid, {"auto_send": auto_send, "steps": [
        {"step_type": "email", "subject": "{role} at {company}", "body": "Hi {first_name}"},
        {"step_type": "wait", "wait_days": 2},
        {"step_type": "stop_if_replied"},
        {"step_type": "email", "subject": "Re: {role}", "body": "Following up, {first_name}"},
    ]})
    assert res["status"] == "ok", res
    return sid


def _enroll(conn, sid, email="pat@acme.test"):
    r = seq.enroll(conn, sid, [{"email": email, "name": "pat lee", "company": "Acme", "role": "ML Engineer"}],
                   now_utc=WED_10)
    assert r["enrolled"] == 1
    return conn.execute("SELECT id FROM sequence_enrollments WHERE recipient_email = ?", (email,)).fetchone()[0]


def test_seeded_sequences_are_profile_neutral(conn):
    names = [s["name"] for s in seq.list_sequences(conn)]
    assert names == ["Hiring manager cold", "Recruiter warm", "Referral ask", "Post-interview thank-you"]
    seq.seed_sequences(conn)  # idempotent
    assert len(seq.list_sequences(conn)) == 4


def test_add_business_days_skips_weekend():
    fri = datetime(2026, 11, 27, 10, 0)
    assert seq.add_business_days(fri, 1) == datetime(2026, 11, 30, 10, 0)  # Monday
    assert seq.add_business_days(fri, 3) == datetime(2026, 12, 2, 10, 0)


def test_review_queue_by_default_no_send(conn):
    sid = _make_sequence(conn, auto_send=False)
    _enroll(conn, sid)
    send = FakeSend()
    r = seq.run_scheduler(conn, WED_10, send, G)
    assert r["drafted"] == 1 and r["sent"] == 0 and send.calls == []
    q = seq.list_queue(conn)
    assert len(q) == 1 and q[0]["subject"] == "ML Engineer at Acme" and q[0]["body"] == "Hi Pat"
    # Running again does not create a duplicate draft.
    seq.run_scheduler(conn, WED_10, send, G)
    assert len(seq.list_queue(conn)) == 1


def test_approve_sends_then_waits_business_days_then_next_step(conn):
    sid = _make_sequence(conn)
    eid = _enroll(conn, sid)
    send = FakeSend()
    seq.run_scheduler(conn, WED_10, send, G)
    item = seq.list_queue(conn)[0]
    r = seq.approve_queue_item(conn, item["id"], now_utc=WED_10, send_fn=send, guardrails=G)
    assert r["sent"] and len(send.calls) == 1
    out = conn.execute("SELECT outreach_type, status FROM email_outreach").fetchall()
    assert [tuple(o) for o in out] == [("sequence", "sent")]

    # Next tick processes the wait step: 2 business days from Wednesday is Friday.
    seq.run_scheduler(conn, WED_10, send, G)
    e = conn.execute("SELECT status, current_step, next_run_at FROM sequence_enrollments WHERE id = ?", (eid,)).fetchone()
    assert e["status"] == "active" and e["current_step"] == 2 and e["next_run_at"] == "2026-11-27 10:00:00"

    # Not due yet on Thursday.
    assert seq.run_scheduler(conn, datetime(2026, 11, 26, 10), send, G)["drafted"] == 0
    # Due on Friday: stop_if_replied passes (no reply), next email drafted.
    fri = datetime(2026, 11, 27, 10)
    assert seq.run_scheduler(conn, fri, send, G)["drafted"] == 1
    assert seq.list_queue(conn)[0]["subject"] == "Re: ML Engineer"


def test_stop_on_reply(conn):
    sid = _make_sequence(conn, auto_send=True)
    eid = _enroll(conn, sid)
    send = FakeSend()
    seq.run_scheduler(conn, WED_10, send, G)       # auto-sends step 1
    seq.run_scheduler(conn, WED_10, send, G)       # schedules wait
    assert len(send.calls) == 1
    # Reply detected by the inbox poller.
    conn.execute("UPDATE email_outreach SET status = 'replied', reply_detected_at = '2026-11-26 08:00:00'")
    conn.commit()
    r = seq.run_scheduler(conn, datetime(2026, 11, 27, 10), send, G)
    assert r["stopped"] == 1 and len(send.calls) == 1
    e = conn.execute("SELECT status, stop_reason FROM sequence_enrollments WHERE id = ?", (eid,)).fetchone()
    assert (e["status"], e["stop_reason"]) == ("stopped", "replied")


def test_auto_send_respects_guardrails_and_defers(conn):
    sid = _make_sequence(conn, auto_send=True)
    _enroll(conn, sid)
    send = FakeSend()
    r = seq.run_scheduler(conn, WED_20, send, G)   # outside window
    assert r["deferred"] == 1 and send.calls == []
    assert seq.list_queue(conn, "approved")[0]["reason"].startswith("Outside sending window")
    seq.run_scheduler(conn, datetime(2026, 11, 26, 10), send, G)  # next morning
    assert len(send.calls) == 1


def test_own_domain_and_suppressed_cannot_enroll_or_send(conn):
    sid = _make_sequence(conn, auto_send=True)
    seq.add_suppression(conn, "acme.test", "unsubscribe")
    r = seq.enroll(conn, sid, [{"email": "pat@acme.test"}], now_utc=WED_10)
    assert r["enrolled"] == 0 and "Suppressed" in r["skipped"][0]["reason"]
    # Suppression added after enrollment stops it before any send.
    _enroll(conn, sid, "sam@other.test")
    seq.add_suppression(conn, "sam@other.test", "bounce")
    send = FakeSend()
    seq.run_scheduler(conn, WED_10, send, G)
    assert send.calls == []


def test_followup_cadence_ignores_sequence_sends(conn):
    from services.followup_cadence import analyze_followups
    conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at, outreach_type) VALUES ('a@x.test','sent','2026-01-01','sequence')")
    conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at, outreach_type) VALUES ('b@x.test','sent','2026-01-01','cold')")
    conn.commit()
    emails = [e["recipient_email"] for e in analyze_followups(conn)["entries"]]
    assert emails == ["b@x.test"]


def test_render_reports_missing_variables():
    text, missing = seq.render("Hi {first_name} at {company}", {"first_name": "Ana"})
    assert text == "Hi Ana at your company" and missing == ["company"]


def test_improve_step_uses_llm_and_handles_failure():
    ok = seq.improve_step("old", "body {role}", llm=lambda *a, **k: "Subject: New one\n\nShorter body {role}")
    assert ok == {"status": "ok", "subject": "New one", "body": "Shorter body {role}"}

    def boom(*a, **k):
        raise RuntimeError("no key")
    assert seq.improve_step("s", "b", llm=boom)["code"] == "llm_unavailable"


# ─── API + isolation ────────────────────────────────────────────────────────

def test_sequence_endpoints_are_per_user(make_user, client):
    ha, _ = make_user("seq-a@example.com")
    hb, _ = make_user("seq-b@example.com")
    seqs = client.get("/api/sequences", headers=ha).json()["sequences"]
    assert len(seqs) == 4
    sid = seqs[0]["id"]
    r = client.post(f"/api/sequences/{sid}/enroll", headers=ha,
                    json={"contacts": [{"email": "lead@acme.test", "name": "Lee"}]})
    assert r.status_code == 200 and r.json()["enrolled"] == 1
    assert len(client.get("/api/sequences/enrollments", headers=ha).json()["enrollments"]) == 1
    assert client.get("/api/sequences/enrollments", headers=hb).json()["enrollments"] == []

    client.post("/api/outreach/suppression", headers=ha, json={"value": "spam.test"})
    assert client.get("/api/outreach/guardrails", headers=hb).json()["suppression"] == []
    assert client.put("/api/outreach/guardrails", headers=ha, json={"daily_cap": 7}).status_code == 200
    assert client.get("/api/outreach/guardrails", headers=hb).json()["guardrails"]["daily_cap"] == 20
    assert client.put("/api/outreach/guardrails", headers=ha, json={"daily_cap": -1}).status_code == 400
    assert client.get("/api/outreach/kpis", headers=ha).json()["sent"] == 0
    assert client.get("/api/insights/overview", headers=hb).json()["low_data"] is True


# ─── Funnel math ────────────────────────────────────────────────────────────

def test_compute_funnel_cumulative_and_conversion():
    # saved-only, applied, replied, screen, interview, offer, plus one more applied
    f = compute_funnel([0, 1, 2, 3, 4, 5, 1])
    assert [s["count"] for s in f] == [7, 6, 4, 3, 2, 1]
    assert f[0]["conversion"] is None
    assert f[1]["conversion"] == round(6 / 7, 4)
    assert f[2]["conversion"] == round(4 / 6, 4)
    assert f[5]["conversion"] == 0.5


def test_compute_funnel_empty_has_no_division_by_zero():
    f = compute_funnel([])
    assert all(s["count"] == 0 and s["conversion"] is None for s in f)


def test_overview_from_db(conn):
    conn.execute("INSERT INTO applications (job_url, platform, status) VALUES ('u1', 'LinkedIn', 'pending')")
    conn.execute("INSERT INTO applications (job_url, platform, status, outcome) VALUES ('u2', 'LinkedIn', 'applied', 'interviewing')")
    conn.execute("INSERT INTO applications (job_url, platform, status) VALUES ('u3', 'greenhouse', 'applied')")
    conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at, reply_detected_at, reply_type) "
                 "VALUES ('a@x.test', 'replied', '2026-11-01 10:00:00', '2026-11-03 10:00:00', 'interested')")
    conn.execute("INSERT INTO email_outreach (recipient_email, status, sent_at) VALUES ('b@x.test', 'sent', '2026-11-01 10:00:00')")
    conn.commit()
    ranks = sorted(o["rank"] for o in collect_opportunities(conn))
    assert ranks == [0, 1, 1, 3, 4]
    ov = get_overview(conn)
    assert [s["count"] for s in ov["funnel"]] == [5, 4, 2, 2, 1, 0]
    ch = {c["channel"]: c for c in ov["by_channel"]}
    assert (ch["linkedin"]["contacted"], ch["linkedin"]["replied"]) == (1, 1)
    assert (ch["email"]["contacted"], ch["email"]["replied"]) == (2, 1)
    assert ch["portal"]["contacted"] == 1 and ch["referral"]["rate"] is None
    assert ov["time_to_response"]["median_days"] == 2.0
    assert ov["low_data"] is True and ov["sample_size"] == 4
