"""
Autopilot
---------
Runs the daily cycle (scrape -> score -> apply -> report) on its own once a day,
for the owner account whose PC hosts the app and its logged-in browser.

Safety defaults: off until enabled, small daily cap, Naukri only (no cold emails,
no LinkedIn) unless the user turns those channels on, unattended answers limited
to the answer bank and profile (review/strict mode), and a summary emailed to the user.
"""

import os
import random
import threading
import time
from datetime import datetime

from worker_ctx import run_with_user

DEFAULTS = {
    "enabled": False,
    "run_at": "09:30",          # local time, HH:MM
    "max_applications": 15,
    "channels": ["naukri"],     # any of: naukri, linkedin, email, redirect
    "scrape_sources": ["naukri", "linkedin", "wellfound", "yc"],
    "email_report": True,
    "last_run_date": None,
    "last_run": None,           # summary dict of the last run
}
ALLOWED_CHANNELS = ("naukri", "linkedin", "email", "redirect")
MAX_CAP = 40                    # hard ceiling for unattended runs

_state = {"running": False, "phase": None, "started_at": None}
_lock = threading.Lock()
_scheduler_started = False


def _owner_uid():
    return int(os.getenv("COOLKIT_LEGACY_USER_ID", "1"))


# ─── Config ─────────────────────────────────────────────────────────────────

def get_config() -> dict:
    import user_settings as us
    cfg = dict(DEFAULTS)
    stored = us.get_setting("autopilot")
    if isinstance(stored, dict):
        cfg.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return cfg


def save_config(updates: dict) -> tuple[dict, list[str]]:
    import user_settings as us
    errors = []
    cfg = get_config()
    if "enabled" in updates:
        cfg["enabled"] = bool(updates["enabled"])
    if "run_at" in updates:
        v = str(updates["run_at"] or "")
        try:
            datetime.strptime(v, "%H:%M")
            cfg["run_at"] = v
        except ValueError:
            errors.append("run_at: use HH:MM (24h)")
    if "max_applications" in updates:
        v = updates["max_applications"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_CAP:
            errors.append(f"max_applications: whole number 1-{MAX_CAP}")
        else:
            cfg["max_applications"] = v
    if "channels" in updates:
        v = updates["channels"]
        if not isinstance(v, list) or any(c not in ALLOWED_CHANNELS for c in v):
            errors.append(f"channels: list from {list(ALLOWED_CHANNELS)}")
        else:
            cfg["channels"] = v
    if "scrape_sources" in updates:
        v = updates["scrape_sources"]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            errors.append("scrape_sources: list of source ids")
        else:
            cfg["scrape_sources"] = v
    if "email_report" in updates:
        cfg["email_report"] = bool(updates["email_report"])
    if not errors:
        us.set_setting("autopilot", cfg)
    return cfg, errors


def get_status() -> dict:
    with _lock:
        st = dict(_state)
    cfg = get_config()
    return {"config": cfg, "running": st["running"], "phase": st["phase"],
            "started_at": st["started_at"], "next_run": _next_run_label(cfg)}


def _next_run_label(cfg: dict) -> str | None:
    if not cfg["enabled"]:
        return None
    if cfg.get("last_run_date") == datetime.now().strftime("%Y-%m-%d"):
        return f"tomorrow at {cfg['run_at']}"
    if datetime.now().strftime("%H:%M") >= cfg["run_at"]:
        return "within the next few minutes"
    return f"today at {cfg['run_at']}"


# ─── Browser + Naukri session ───────────────────────────────────────────────

def _ensure_browser() -> tuple[bool, str]:
    """Start the visible app browser if needed. Returns (ok, note)."""
    from services.browser_service import browser_state, _run_on_browser_thread, _start_browser
    if browser_state.get("page") and browser_state.get("running"):
        return True, "browser already running"
    try:
        _run_on_browser_thread(_start_browser, timeout=90)
    except Exception as e:
        return False, f"could not start browser: {str(e)[:120]}"
    return bool(browser_state.get("page")), "browser started"


def _naukri_logged_in() -> bool:
    from services.browser_service import browser_state, _run_on_browser_thread

    def _check():
        page = browser_state["page"]
        page.goto("https://www.naukri.com/mnjuser/homepage", wait_until="domcontentloaded", timeout=45000)
        time.sleep(3)
        return "/mnjuser/" in page.url and "login" not in page.url

    try:
        return bool(_run_on_browser_thread(_check, timeout=90))
    except Exception:
        return False


# ─── Run ────────────────────────────────────────────────────────────────────

def run_now(trigger: str = "manual") -> dict:
    """Start one autopilot cycle in the background (owner only)."""
    with _lock:
        if _state["running"]:
            return {"status": "error", "message": "Autopilot is already running"}
        _state.update(running=True, phase="starting", started_at=datetime.now().isoformat())
    t = threading.Thread(target=run_with_user(_owner_uid(), _run_cycle, trigger), daemon=True)
    t.start()
    return {"status": "started"}


def _run_cycle(trigger: str):
    from services import orchestrator as orch
    from services.auto_apply import auto_apply_state, _apply_lock
    from db import init_db, get_today_quota

    cfg = get_config()
    notes = []
    summary = {"trigger": trigger, "started_at": datetime.now().isoformat()}
    try:
        with _lock:
            _state["phase"] = "browser"
        channels = list(cfg["channels"])
        needs_browser = any(c in channels for c in ("naukri", "linkedin"))
        if needs_browser:
            ok, note = _ensure_browser()
            notes.append(note)
            if ok and "naukri" in channels and not _naukri_logged_in():
                channels.remove("naukri")
                notes.append("Naukri is logged out: skipped Naukri applies. Log in once in the app browser.")

        # Unattended: only answers from the answer bank / profile are sent.
        with _apply_lock:
            auto_apply_state["review"] = True

        with _lock:
            _state["phase"] = "cycle"
        orch.run_daily_cycle(max_applications=min(cfg["max_applications"], MAX_CAP),
                             run_scrapers=True, channels=channels,
                             scrape_sources=cfg["scrape_sources"])

        conn = init_db()
        try:
            quota = get_today_quota(conn)
            rows = conn.execute(
                "SELECT job_title, company, status, apply_method, error_message FROM applications "
                "WHERE date(applied_at) = date('now','localtime') ORDER BY id DESC LIMIT 60").fetchall()
        except Exception:
            quota, rows = {}, []
        finally:
            conn.close()
        with _apply_lock:
            log = list(auto_apply_state.get("log", []))
        needs = [e for e in log if e.get("type") == "needs_attention"]
        summary.update(applied=quota.get("applied", 0), failed=quota.get("failed", 0),
                       needs_attention=len(needs), notes=notes,
                       finished_at=datetime.now().isoformat())
        if cfg["email_report"]:
            _email_report(summary, rows, needs)
    except Exception as e:
        summary.update(error=str(e)[:300], notes=notes)
    finally:
        cfg = get_config()
        cfg["last_run_date"] = datetime.now().strftime("%Y-%m-%d")
        cfg["last_run"] = summary
        import user_settings as us
        us.set_setting("autopilot", cfg)
        with _lock:
            _state.update(running=False, phase=None)


def _email_report(summary: dict, rows, needs: list):
    import user_settings as us
    from services.email_service import send_email
    to = (us.get_profile().get("email") or us.get_smtp_config().get("from_email") or "").strip()
    if not to:
        return
    lines = [f"Autopilot run ({summary['trigger']}) finished.",
             f"Applied today: {summary.get('applied', 0)}   Failed: {summary.get('failed', 0)}   "
             f"Needs your answer: {summary.get('needs_attention', 0)}", ""]
    for n in summary.get("notes", []):
        lines.append(f"Note: {n}")
    if needs:
        lines += ["", "Needs you (add the answer in coolkit, it will retry next run):"]
        lines += [f"  - {e.get('job')} at {e.get('company')}: {e.get('error')}" for e in needs[:20]]
    if rows:
        lines += ["", "Today's applications:"]
        for r in rows:
            r = dict(r)
            extra = f" ({r['error_message']})" if r.get("error_message") else ""
            lines.append(f"  - [{r['status']}] {r['job_title']} at {r['company']} via {r['apply_method']}{extra}")
    try:
        send_email(to, f"coolkit autopilot: {summary.get('applied', 0)} applied today", "\n".join(lines))
    except Exception:
        pass


# ─── Scheduler ──────────────────────────────────────────────────────────────

def _scheduler_loop():
    import db
    while True:
        time.sleep(60)
        token = db.current_user_id.set(_owner_uid())
        try:
            cfg = get_config()
            now = datetime.now()
            today = now.strftime("%Y-%m-%d")
            if (cfg["enabled"] and cfg.get("last_run_date") != today
                    and now.strftime("%H:%M") >= cfg["run_at"]):
                time.sleep(random.uniform(0, 600))  # jitter so runs don't fire at the exact minute
                run_now(trigger="scheduled")
        except Exception as e:
            print(f"[autopilot] scheduler error: {e}")
        finally:
            db.current_user_id.reset(token)


def start_scheduler():
    global _scheduler_started
    if _scheduler_started or os.getenv("COOLKIT_AUTOPILOT_SCHEDULER", "1") == "0":
        return
    _scheduler_started = True
    threading.Thread(target=_scheduler_loop, daemon=True, name="autopilot-scheduler").start()
    print("[autopilot] scheduler started (checks every minute)")
