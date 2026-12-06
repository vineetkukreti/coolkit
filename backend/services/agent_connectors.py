"""Agent Hub connectors: browser provider (for public-web research), coding-agent
CLIs (claude / codex / agy) and the built-in LLM chain as fallback runner.

Per-user settings live under the `agent_connectors` key in the user's own
`user_settings` table; the Obscura API key is Fernet-encrypted like other keys
and only ever returned masked.

Safety rules:
- The logged-in LinkedIn browser (`_browser_cmd_q`) is NEVER used here. Public-web
  research uses either a fresh, throwaway headless Chromium (default) or a remote
  CDP endpoint (Obscura).
- CLI runners are executed with an argv list (no shell), the prompt as a single
  argument, a timeout, stdin closed and a scratch cwd. The agy template may only
  launch the `agy` binary.
- CLI runners use the host's installed CLIs and their logins, so in multi-user
  mode they are limited to the legacy owner unless COOLKIT_CLI_RUNNERS=all.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import quote_plus, urlparse

import user_settings as us

SETTINGS_KEY = "agent_connectors"
BROWSER_PROVIDERS = ("playwright", "obscura")
RUNNERS = ("builtin", "claude", "codex", "agy")
CLI_RUNNERS = ("claude", "codex", "agy")
DEFAULT_AGY_TEMPLATE = "agy -p {prompt}"
# Which engine writes text (emails, evaluations, extraction): "api" = Ollama/NVIDIA/Gemini
# chain; a CLI name = that coding-agent terminal does the work and no AI API is called.
AI_ENGINES = ("api", "claude", "codex", "agy")
CLI_TIMEOUT_S = 300
MAX_PROMPT_CHARS = 20000
MAX_OUTPUT_CHARS = 60000
BROWSER_TIMEOUT_S = 45

_DEFAULTS = {
    "browser_provider": "playwright",
    "obscura_cdp_url": "",
    "obscura_api_key_enc": "",
    "default_runner": "builtin",
    "agy_template": DEFAULT_AGY_TEMPLATE,
    "ai_engine": "api",
}


# ─── Settings ───────────────────────────────────────────────────────────────

def get_connectors() -> dict:
    stored = us.get_setting(SETTINGS_KEY)
    out = dict(_DEFAULTS)
    if isinstance(stored, dict):
        out.update({k: v for k, v in stored.items() if k in _DEFAULTS})
    return out


def obscura_api_key() -> str:
    return us.decrypt(get_connectors().get("obscura_api_key_enc") or "")


def public_connectors() -> dict:
    c = get_connectors()
    key = obscura_api_key()
    return {
        "browser_provider": c["browser_provider"],
        "obscura_cdp_url": c["obscura_cdp_url"],
        "obscura_api_key_set": bool(key),
        "obscura_api_key_masked": us.mask(key),
        "default_runner": c["default_runner"],
        "agy_template": c["agy_template"],
        "agy_template_verified": False,
        "ai_engine": c["ai_engine"],
        "cli_runners_allowed": cli_runners_allowed(),
    }


def validate_cdp_url(url: str) -> str:
    """Return an error message, or '' if the URL is acceptable."""
    url = (url or "").strip()
    if not url:
        return "CDP URL is required for Obscura (e.g. ws://127.0.0.1:9222)."
    if len(url) > 500:
        return "CDP URL is too long."
    p = urlparse(url)
    if p.scheme not in ("ws", "wss", "http", "https") or not p.hostname:
        return "CDP URL must start with ws://, wss://, http:// or https:// and include a host."
    return ""


def validate_agy_template(template: str) -> str:
    template = (template or "").strip()
    if not template:
        return "Template is required."
    if len(template) > 300:
        return "Template is too long."
    try:
        parts = shlex.split(template)
    except ValueError as e:
        return f"Template could not be parsed: {e}"
    if not parts or os.path.basename(parts[0]) != "agy":
        return "Template must start with the agy command."
    if not any("{prompt}" in p for p in parts[1:]):
        return "Template must contain {prompt}."
    return ""


def save_connectors(updates: dict) -> dict:
    if not isinstance(updates, dict):
        return {"status": "error", "message": "Invalid payload"}
    c = get_connectors()
    errors = []
    if "browser_provider" in updates:
        if updates["browser_provider"] not in BROWSER_PROVIDERS:
            errors.append("browser_provider must be playwright or obscura")
        else:
            c["browser_provider"] = updates["browser_provider"]
    if "obscura_cdp_url" in updates:
        url = str(updates["obscura_cdp_url"] or "").strip()
        err = validate_cdp_url(url) if url else ""
        if err:
            errors.append(err)
        else:
            c["obscura_cdp_url"] = url
    if updates.get("obscura_api_key") is not None:
        key = str(updates["obscura_api_key"]).strip()
        # Empty string clears; a masked preview sent back unchanged is ignored.
        if not key.startswith("••••"):
            c["obscura_api_key_enc"] = us.encrypt(key) if key else ""
    if "default_runner" in updates:
        if updates["default_runner"] not in RUNNERS:
            errors.append("default_runner must be one of " + ", ".join(RUNNERS))
        else:
            c["default_runner"] = updates["default_runner"]
    if "ai_engine" in updates:
        if updates["ai_engine"] not in AI_ENGINES:
            errors.append("ai_engine must be one of " + ", ".join(AI_ENGINES))
        else:
            c["ai_engine"] = updates["ai_engine"]
    if "agy_template" in updates:
        err = validate_agy_template(updates["agy_template"])
        if err:
            errors.append(err)
        else:
            c["agy_template"] = updates["agy_template"].strip()
    if c["browser_provider"] == "obscura" and not c["obscura_cdp_url"]:
        errors.append("Set an Obscura CDP URL before selecting Obscura.")
    if errors:
        return {"status": "error", "message": "; ".join(errors), "errors": errors}
    us.set_setting(SETTINGS_KEY, c)
    return {"status": "ok", "message": "Connectors saved", "connectors": public_connectors()}


# ─── Coding-agent CLIs ──────────────────────────────────────────────────────

def cli_runners_allowed() -> bool:
    return us.is_legacy_owner() or os.getenv("COOLKIT_CLI_RUNNERS", "").strip().lower() == "all"


def detect_clis(which=shutil.which, run=subprocess.run) -> list[dict]:
    """Detect claude / codex / agy on PATH and read `--version`."""
    out = []
    for name in CLI_RUNNERS:
        path = which(name)
        info = {"name": name, "installed": bool(path), "path": path or "", "version": "",
                "verified_invocation": name != "agy"}
        if path:
            try:
                res = run([path, "--version"], capture_output=True, text=True, timeout=10,
                          stdin=subprocess.DEVNULL, check=False)
                info["version"] = ((res.stdout or res.stderr or "").strip().splitlines() or [""])[0][:120]
            except (OSError, subprocess.TimeoutExpired) as e:
                info["version"] = ""
                info["error"] = f"--version failed: {str(e)[:120]}"
        out.append(info)
    return out


LEAN_SYSTEM = "You are a careful assistant for a job seeker. Follow the instructions exactly."
WEB_TOOLS = "WebSearch,WebFetch"


def build_runner_command(runner: str, prompt: str, agy_template: str = DEFAULT_AGY_TEMPLATE,
                         which=shutil.which, web: bool = False, system: str = "") -> list[str]:
    """Build the argv for a CLI runner. The prompt is always exactly one argv element
    (or embedded inside one template token) — never interpreted by a shell."""
    if runner not in CLI_RUNNERS:
        raise ValueError(f"unknown CLI runner {runner!r}")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is empty")
    if "\x00" in prompt:
        raise ValueError("prompt contains a NUL byte")
    prompt = prompt[:MAX_PROMPT_CHARS]
    exe = which(runner)
    if not exe:
        raise FileNotFoundError(f"{runner} is not installed on this server (not on PATH)")
    if runner == "claude":
        # Lean mode: no MCP servers, user settings, plugins or session files and our
        # own short system prompt — ~35x fewer tokens per call than a default run.
        # Tools are off unless this is a web-research task.
        cmd = [exe, "-p", prompt, "--output-format", "json", "--strict-mcp-config",
               "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
               "--system-prompt", (system or LEAN_SYSTEM)[:4000], "--tools", WEB_TOOLS if web else ""]
        if web:
            cmd += ["--allowedTools", WEB_TOOLS]
        return cmd
    if runner == "codex":
        return [exe, "exec", "--skip-git-repo-check"] + (["--search"] if web else []) + [prompt]
    err = validate_agy_template(agy_template)
    if err:
        raise ValueError(err)
    parts = shlex.split(agy_template)
    return [exe] + [p.replace("{prompt}", prompt) if "{prompt}" in p else p for p in parts[1:]]


def _parse_cli_output(runner: str, stdout: str) -> tuple[str, float | None]:
    """(text, cost_usd) — claude's JSON output carries result + total_cost_usd."""
    if runner == "claude":
        import json
        try:
            data = json.loads(stdout)
            if isinstance(data, dict):
                cost = data.get("total_cost_usd", data.get("cost_usd"))
                return str(data.get("result") or ""), float(cost) if cost is not None else None
        except (ValueError, TypeError):
            pass
    return stdout, None


def run_cli(runner: str, prompt: str, timeout: int = CLI_TIMEOUT_S, run=subprocess.run,
            which=shutil.which, web: bool = False, system: str = "") -> dict:
    """Run a coding-agent CLI. Returns {status, output, cost, command} or {status:error, message}."""
    if not cli_runners_allowed():
        return {"status": "error", "message": "CLI runners are disabled for this account on a shared server."}
    c = get_connectors()
    try:
        if system and runner != "claude":  # only claude takes a separate system prompt
            prompt = f"{system}\n\n{prompt}"
            system = ""
        cmd = build_runner_command(runner, prompt, c.get("agy_template") or DEFAULT_AGY_TEMPLATE, which=which,
                                   web=web, system=system)
    except (ValueError, FileNotFoundError) as e:
        return {"status": "error", "message": str(e)}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="coolkit-agent-") as cwd:
        try:
            res = run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd,
                      stdin=subprocess.DEVNULL, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return {"status": "error", "message": f"{runner} timed out after {timeout}s"}
        except OSError as e:
            return {"status": "error", "message": f"Could not start {runner}: {str(e)[:200]}"}
    if res.returncode != 0:
        tail = (res.stderr or res.stdout or "").strip()[-400:]
        return {"status": "error", "message": f"{runner} exited with code {res.returncode}: {tail}"}
    text, cost = _parse_cli_output(runner, res.stdout or "")
    return {"status": "ok", "output": text[:MAX_OUTPUT_CHARS], "cost_usd": cost,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "command": [os.path.basename(cmd[0])] + ["<prompt>" if prompt[:50] in a else a for a in cmd[1:]]}


def active_ai_engine() -> str:
    """The CLI that should write AI text for the current user, or "" for the API chain."""
    try:
        engine = get_connectors().get("ai_engine") or "api"
    except Exception:
        return ""
    if engine in CLI_RUNNERS and cli_runners_allowed():
        return engine
    return ""


_ENGINE_SLOTS = threading.Semaphore(int(os.getenv("COOLKIT_CLI_CONCURRENCY", "2")))


def call_engine(engine: str, prompt: str, system_prompt: str = "", timeout: int = 240, web: bool = False) -> str:
    """Run one text-generation request on a coding-agent CLI. Raises on failure."""
    full = prompt + ("\n\nReply with only the requested output." if web else
                     "\n\nReply with only the requested output. Do not use tools, read files or run commands.")
    with _ENGINE_SLOTS:
        res = run_cli(engine, full, timeout=timeout, web=web, system=system_prompt.strip())
    if res.get("status") != "ok" or not (res.get("output") or "").strip():
        raise RuntimeError(res.get("message") or f"{engine} returned an empty response")
    return res["output"].strip()


def run_builtin(prompt: str, system: str = "", max_tokens: int = 2000, llm=None) -> dict:
    if llm is None:
        from llm.client import call_cloud_llm as llm
    started = time.monotonic()
    try:
        text = llm(prompt[:MAX_PROMPT_CHARS], system_prompt=system, max_tokens=max_tokens, temperature=0.4)
    except Exception as e:
        return {"status": "error", "message": f"AI provider error: {str(e)[:200]}"}
    if not (text or "").strip():
        return {"status": "error", "message": "AI provider returned an empty response"}
    return {"status": "ok", "output": text[:MAX_OUTPUT_CHARS], "cost_usd": None,
            "latency_ms": int((time.monotonic() - started) * 1000)}


def run_prompt(runner: str, prompt: str, system: str = "", llm=None, run=subprocess.run,
               which=shutil.which, web: bool = False) -> dict:
    """Run a prompt on the chosen runner; CLI failures fall back to the built-in LLM.
    web=True lets the CLI agent search and read the web itself (claude/codex)."""
    if runner in CLI_RUNNERS:
        res = run_cli(runner, prompt, run=run, which=which, web=web, system=system)
        if res["status"] == "ok":
            return {**res, "runner": runner}
        fb = run_builtin(prompt, system, llm=llm)
        return {**fb, "runner": "builtin", "fallback_reason": res["message"]}
    return {**run_builtin(prompt, system, llm=llm), "runner": "builtin"}


# ─── Browser provider (public web only) ─────────────────────────────────────

def _in_thread(fn, timeout: float = BROWSER_TIMEOUT_S):
    """Run sync-Playwright code on a fresh thread (no asyncio loop, isolated from
    the LinkedIn browser thread). Returns fn()'s result or raises."""
    box: dict = {}

    def _target():
        try:
            box["result"] = fn()
        except BaseException as e:  # noqa: BLE001 — surfaced to caller
            box["error"] = e

    t = threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError(f"browser task timed out after {int(timeout)}s")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def _cdp_headers(api_key: str) -> dict:
    # UNVERIFIED: Obscura's README documents OBSCURA_CDP_TOKEN but not the client
    # transport; we send it as a bearer header.
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _with_browser(task, provider: str | None = None, cdp_url: str | None = None,
                  api_key: str | None = None, sync_playwright=None):
    """Open a throwaway browser for `task(browser)`. Never the logged-in LinkedIn one."""
    c = get_connectors()
    provider = provider or c["browser_provider"]
    if sync_playwright is None:
        from playwright.sync_api import sync_playwright

    def _go():
        with sync_playwright() as p:
            if provider == "obscura":
                url = cdp_url if cdp_url is not None else c["obscura_cdp_url"]
                key = api_key if api_key is not None else obscura_api_key()
                # Only pass headers when non-empty: Playwright skips serialising an
                # empty dict and the driver then rejects it ("expected array").
                kw = {"headers": _cdp_headers(key)} if key else {}
                browser = p.chromium.connect_over_cdp(url, timeout=20000, **kw)
            else:
                browser = p.chromium.launch(headless=True)
            try:
                return task(browser)
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
    return _in_thread(_go)


def _friendly_browser_error(e: Exception) -> str:
    msg = str(e)
    low = msg.lower()
    if "econnrefused" in low or "connection refused" in low:
        return "Connection refused — is Obscura running and is the port published? (" + msg[:120] + ")"
    if "401" in low or "403" in low or "unauthorized" in low or "forbidden" in low:
        return "Obscura rejected the credentials — check the API key/token."
    if "timeout" in low or "timed out" in low:
        return "Timed out connecting to the browser endpoint."
    if "executable doesn't exist" in low:
        return "Playwright Chromium is not installed (run: playwright install chromium)."
    return f"Browser error: {msg[:200]}"


def test_browser_connection(provider: str | None = None, cdp_url: str | None = None,
                            api_key: str | None = None, sync_playwright=None) -> dict:
    """Connect, open example.com, return the title."""
    c = get_connectors()
    provider = provider or c["browser_provider"]
    if provider not in BROWSER_PROVIDERS:
        return {"status": "error", "message": "Unknown browser provider"}
    if provider == "obscura":
        url = cdp_url if cdp_url is not None else c["obscura_cdp_url"]
        err = validate_cdp_url(url)
        if err:
            return {"status": "error", "message": err}
        cdp_url = url

    def task(browser):
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto("https://example.com", timeout=20000)
        title = page.title()
        ctx.close()
        return title

    started = time.monotonic()
    try:
        title = _with_browser(task, provider, cdp_url, api_key, sync_playwright=sync_playwright)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": _friendly_browser_error(e), "provider": provider}
    return {"status": "ok", "message": f"Connected — page title: {title}", "title": title,
            "provider": provider, "latency_ms": int((time.monotonic() - started) * 1000)}


_PUBLIC_SCHEMES = ("http", "https")


def web_research(query: str, max_pages: int = 3, sync_playwright=None) -> dict:
    """Search the public web (DuckDuckGo HTML) and read the top results.

    Returns {status, pages:[{url,title,text}], provider}. Pages are public-web content
    and must be presented to the user as web-sourced with their URLs.
    """
    query = (query or "").strip()[:200]
    if not query:
        return {"status": "error", "message": "Query is empty"}
    provider = get_connectors()["browser_provider"]

    def task(browser):
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto(f"https://html.duckduckgo.com/html/?q={quote_plus(query)}", timeout=20000)
        links = page.eval_on_selector_all(
            "a.result__a", "els => els.slice(0, 8).map(e => ({href: e.href, title: e.textContent}))")
        pages = []
        for link in links or []:
            href = _unwrap_ddg(link.get("href") or "")
            if urlparse(href).scheme not in _PUBLIC_SCHEMES or len(pages) >= max_pages:
                continue
            try:
                page.goto(href, timeout=15000)
                text = page.inner_text("body")[:6000]
            except Exception:
                continue
            pages.append({"url": href, "title": (link.get("title") or "").strip()[:200],
                          "text": re.sub(r"\s+", " ", text)})
        ctx.close()
        return pages

    try:
        pages = _with_browser(task, sync_playwright=sync_playwright)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": _friendly_browser_error(e), "provider": provider}
    if not pages:
        return {"status": "error", "message": "No readable web results (search may have been blocked).",
                "provider": provider}
    return {"status": "ok", "pages": pages, "provider": provider}


def _unwrap_ddg(href: str) -> str:
    from urllib.parse import parse_qs, unquote
    p = urlparse(href)
    if "duckduckgo.com" in (p.hostname or "") and p.path.startswith("/l/"):
        target = parse_qs(p.query).get("uddg", [""])[0]
        return unquote(target)
    return href
