"""Browser service — all Playwright browser management runs here."""

import os
import queue as _queue
import random
import time
import threading
from pathlib import Path


# ───────────────────────────────────────────────
# Browser thread infrastructure
# ───────────────────────────────────────────────
# Playwright requires ALL operations on the same thread that created the context.
# FastAPI runs sync endpoints in a threadpool, causing "Cannot switch to a different thread".
# Fix: a dedicated browser thread with a command queue.

_browser_cmd_q = _queue.Queue()   # (command, args, result_queue)
_browser_thread = None


def _get_browser_locale() -> str:
    try:
        from config import REGIONS, ACTIVE_REGIONS
        return REGIONS.get(ACTIVE_REGIONS[0], {}).get("locale", "en-US")
    except Exception:
        return "en-US"


def _get_browser_timezone() -> str:
    try:
        from config import REGIONS, ACTIVE_REGIONS
        return REGIONS.get(ACTIVE_REGIONS[0], {}).get("timezone", "Asia/Kolkata")
    except Exception:
        return "Asia/Kolkata"


def _get_browser_geolocation() -> dict:
    try:
        from config import REGIONS, ACTIVE_REGIONS
        return REGIONS.get(ACTIVE_REGIONS[0], {}).get("geolocation", {"latitude": 12.97, "longitude": 77.59})
    except Exception:
        return {"latitude": 12.97, "longitude": 77.59}


def _browser_worker(cmd_q):
    """Dedicated thread that owns all Playwright objects."""
    while True:
        cmd, args, result_q = cmd_q.get()
        if cmd == "__stop_thread__":
            result_q.put(None)
            break
        try:
            rv = cmd(*args)
            result_q.put(("ok", rv))
        except Exception as e:
            result_q.put(("error", e))


def _run_on_browser_thread(fn, *args, timeout=60):
    """Execute fn on the browser thread and return the result."""
    global _browser_thread
    if _browser_thread is None or not _browser_thread.is_alive():
        _browser_thread = threading.Thread(target=_browser_worker, args=(_browser_cmd_q,), daemon=True)
        _browser_thread.start()
    rq = _queue.Queue()
    _browser_cmd_q.put((fn, args, rq))
    try:
        status, result = rq.get(timeout=timeout)
    except _queue.Empty:
        raise TimeoutError(f"Browser thread did not respond within {timeout}s")
    if status == "error":
        raise result
    return result


def _retire_browser_thread():
    """Abandon a stuck browser thread without touching its Playwright objects.

    Playwright's sync objects are bound to the thread that created them; using
    them from another thread raises greenlet errors and leaves that thread's
    event loop half-alive, so every later start fails with "Sync API inside the
    asyncio loop". Instead, give the next command a fresh queue and thread.
    """
    global _browser_thread, _browser_cmd_q
    _browser_cmd_q = _queue.Queue()
    _browser_thread = None
    for k in ("pw", "browser", "page"):
        browser_state[k] = None
    for k in [k for k in browser_state if k.endswith("_page")]:
        browser_state[k] = None
    browser_state.update(running=False, logged_in=False, status="stopped")


# ───────────────────────────────────────────────
# Browser state
# ───────────────────────────────────────────────

browser_state = {
    "pw": None,
    "browser": None,
    "page": None,
    "running": False,
    "logged_in": False,
    "status": "stopped",       # stopped | starting | ready | error
}


# ───────────────────────────────────────────────
# Playwright browser engine
# ───────────────────────────────────────────────

def _start_browser():
    """Launch Playwright browser with strong anti-detection measures.

    Uses a persistent profile so LinkedIn remembers the session between runs.
    All fingerprinting mitigations are applied to look like a real Chrome browser.
    """
    from playwright.sync_api import sync_playwright
    import glob as _glob
    profile_dir = str(Path("data/browser_profiles/main").resolve())
    os.makedirs(profile_dir, exist_ok=True)
    # Clean stale lock files from crashed sessions
    for lock in _glob.glob(os.path.join(profile_dir, "Singleton*")):
        try:
            os.remove(lock)
        except OSError:
            pass
    pw = sync_playwright().start()
    try:
        _launch_into_state(pw, profile_dir)
    except BaseException:
        # Don't leave an orphaned Playwright loop on the browser thread.
        try:
            pw.stop()
        except Exception:
            pass
        raise


def _launch_into_state(pw, profile_dir):
    # Randomize viewport slightly each session (real users have varied screens)
    vp_width = random.choice([1280, 1366, 1440, 1536, 1600])
    vp_height = random.choice([800, 900, 960, 1024])

    context = pw.chromium.launch_persistent_context(
        user_data_dir=profile_dir,
        headless=False,
        slow_mo=random.randint(600, 1200),  # slower — mimics human typing/clicking
        viewport={"width": vp_width, "height": vp_height},
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        locale=_get_browser_locale(),
        timezone_id=_get_browser_timezone(),
        geolocation=_get_browser_geolocation(),
        permissions=["geolocation"],
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        ignore_default_args=["--enable-automation"],
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.add_init_script("""
        // Hide webdriver flag
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });

        // Fake realistic plugin list (Chrome on Linux)
        Object.defineProperty(navigator, 'plugins', {
            get: () => {
                const plugins = [
                    { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer' },
                    { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai' },
                    { name: 'Native Client', filename: 'internal-nacl-plugin' },
                ];
                plugins.length = 3;
                return plugins;
            }
        });

        // Fake Chrome runtime
        window.chrome = { runtime: {}, loadTimes: function(){}, csi: function(){} };

        // Fix permissions API (Playwright leaves fingerprints here)
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) =>
            parameters.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : originalQuery(parameters);

        // Realistic screen properties
        Object.defineProperty(screen, 'colorDepth', { get: () => 24 });
        Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });
        Object.defineProperty(navigator, 'deviceMemory', { get: () => 8 });
        Object.defineProperty(navigator, 'maxTouchPoints', { get: () => 0 });

        // Hide automation-related properties
        delete navigator.__proto__.webdriver;
    """)
    browser_state["pw"] = pw
    browser_state["browser"] = context
    browser_state["page"] = page
    browser_state["running"] = True
    browser_state["status"] = "ready"


def get_lane_page(key: str):
    """A second tab in the same logged-in browser (e.g. 'naukri_page'), created on demand.
    Runs on the browser thread. Returns None if the browser isn't running."""
    ctx = browser_state.get("browser")
    if not ctx or not browser_state.get("running"):
        return None
    page = browser_state.get(key)
    try:
        if page is not None and not page.is_closed():
            return page
    except Exception:
        pass
    page = ctx.new_page()
    browser_state[key] = page
    return page


def _stop_browser():
    try:
        ctx = browser_state["browser"]
        if ctx:
            ctx.close()
        if browser_state["pw"]:
            browser_state["pw"].stop()
    except Exception:
        pass
    browser_state["pw"] = None
    browser_state["browser"] = None
    browser_state["page"] = None
    browser_state["running"] = False
    browser_state["logged_in"] = False
    browser_state["status"] = "stopped"


# ───────────────────────────────────────────────
# Browser thread commands (run on dedicated thread)
# ───────────────────────────────────────────────

def _do_start_browser():
    """Runs on the browser thread."""
    _start_browser()
    page = browser_state["page"]
    if page:
        try:
            page.goto("https://www.linkedin.com/login", timeout=15000)
        except Exception:
            pass


def _do_open_login():
    """Runs on the browser thread."""
    page = browser_state["page"]
    if not page:
        raise RuntimeError("No page available")
    page.goto("https://www.linkedin.com/login", timeout=15000)


def _do_check_login():
    """Runs on the browser thread."""
    page = browser_state["page"]
    if not page:
        return False
    page.goto("https://www.linkedin.com/feed/", timeout=10000)
    time.sleep(2)
    is_logged = "/feed" in page.url or "/in/" in page.url
    browser_state["logged_in"] = is_logged
    return is_logged


def _do_stop_browser():
    """Runs on the browser thread."""
    _stop_browser()


# ───────────────────────────────────────────────
# Job-site logins (setup wizard): LinkedIn, Naukri
# ───────────────────────────────────────────────
# The user logs in by hand in the app's own browser window; the session lives in
# the persistent profile, so it survives restarts. Status is read from the
# sites' long-lived auth cookies, which never navigates a tab the user may be
# typing into.

PROFILE_DIR = Path("data/browser_profiles/main")

JOB_SITES = {
    "linkedin": {
        "label": "LinkedIn",
        "login_url": "https://www.linkedin.com/login",
        "domain": "linkedin.com",
        "auth_cookies": ("li_at",),
    },
    "naukri": {
        "label": "Naukri",
        "login_url": "https://www.naukri.com/nlogin/login",
        "domain": "naukri.com",
        "auth_cookies": ("nauk_rt", "nauk_at"),
    },
}


def _logged_in_from_cookies(cookies) -> dict:
    """cookies: iterable of (domain, name, expires_unix or None/-1/0 for session)."""
    now = time.time()
    out = {k: False for k in JOB_SITES}
    for domain, name, expires in cookies:
        for key, site in JOB_SITES.items():
            if name in site["auth_cookies"] and (domain or "").lstrip(".").endswith(site["domain"]):
                if expires in (None, -1, 0) or expires > now:
                    out[key] = True
    return out


def _profile_cookie_rows() -> list:
    """Read cookie names/expiry from the stopped browser's profile (values are not read)."""
    import shutil
    import sqlite3
    import tempfile
    db = PROFILE_DIR / "Default" / "Cookies"
    if not db.exists():
        db = PROFILE_DIR / "Default" / "Network" / "Cookies"
    if not db.exists():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "Cookies"
        shutil.copyfile(db, copy)  # the live file may be locked
        con = sqlite3.connect(copy)
        try:
            rows = con.execute(
                "SELECT host_key, name, expires_utc FROM cookies "
                "WHERE host_key LIKE '%linkedin.com' OR host_key LIKE '%naukri.com'").fetchall()
        finally:
            con.close()
    # Chrome stores microseconds since 1601-01-01; 0 = session cookie.
    return [(h, n, (e / 1_000_000 - 11_644_473_600) if e else 0) for h, n, e in rows]


def _do_site_status() -> dict:
    """Runs on the browser thread."""
    ctx = browser_state.get("browser")
    rows = [(c.get("domain"), c.get("name"), c.get("expires")) for c in ctx.cookies()]
    return _logged_in_from_cookies(rows)


def job_site_status() -> dict:
    """{site: {label, logged_in}} for LinkedIn and Naukri, without opening anything."""
    try:
        if browser_state.get("running") and browser_state.get("browser"):
            status = _run_on_browser_thread(_do_site_status, timeout=15)
        else:
            status = _logged_in_from_cookies(_profile_cookie_rows())
    except Exception:
        status = {k: False for k in JOB_SITES}
    if status.get("linkedin"):
        browser_state["logged_in"] = True
    return {k: {"label": JOB_SITES[k]["label"], "logged_in": bool(status.get(k))} for k in JOB_SITES}


def _do_open_site_login(site: str):
    """Runs on the browser thread: start the browser if needed and show the site's login page."""
    if not browser_state.get("running"):
        _start_browser()
    page = get_lane_page("login_page") or browser_state["page"]
    page.goto(JOB_SITES[site]["login_url"], timeout=30000)
    try:
        page.bring_to_front()
    except Exception:
        pass
