"""Social Studio content sources.

Every candidate topic comes from the *current user's* own data:
- project:  projects/experience from the per-user profile + Resume Builder snapshot
- github:   public repos of the GitHub username in the user's Social settings
            (public REST API, no token; rate limits reported, never retried in a loop)
- study / manual: text the user typed

Each candidate is {source_type, source_ref, topic, text}. `text` is the only fact
base the generator may use, so nothing outside it can end up in a caption.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time

import requests

GITHUB_API = "https://api.github.com"
_GH_TTL_S = 600
_gh_cache: dict[str, tuple[float, list[dict]]] = {}   # keyed by public username only
_gh_lock = threading.Lock()
_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def _s(v) -> str:
    return str(v).strip() if v is not None else ""


def _list(v) -> list[str]:
    if isinstance(v, str):
        v = [x for x in v.split(",")]
    return [_s(x) for x in (v or []) if _s(x)]


def normalize_github_username(value: str) -> str:
    """Accept 'name', '@name' or a github.com URL; return '' if invalid."""
    v = _s(value).rstrip("/")
    m = re.search(r"github\.com/([^/?#]+)", v)
    if m:
        v = m.group(1)
    v = v.lstrip("@")
    return v if _USERNAME_RE.match(v) else ""


# ─── Projects / experience ──────────────────────────────────────────────────

def project_candidates() -> list[dict]:
    import user_settings as us
    profile = us.get_profile() or {}
    snapshot = {}
    try:
        from services.resume_builder import get_latest_snapshot
        latest = get_latest_snapshot()
        snapshot = (latest or {}).get("snapshot") or {}
    except Exception:
        snapshot = {}

    out, seen = [], set()

    def add(name, desc, skills, url="", kind="project"):
        name = _s(name)
        if not name or name.lower() in seen:
            return
        seen.add(name.lower())
        lines = [f"{'Project' if kind == 'project' else 'Role'}: {name}"]
        if desc:
            lines.append(f"Description: {desc}")
        if skills:
            lines.append(f"Tech: {', '.join(skills)}")
        if url:
            lines.append(f"Link: {url}")
        out.append({"source_type": "project", "source_ref": f"{kind}:{name.lower()}",
                    "topic": name, "text": "\n".join(lines)})

    for p in snapshot.get("projects") or []:
        if isinstance(p, dict):
            add(p.get("name"), _s(p.get("description")), _list(p.get("skills")), _s(p.get("url")))
    for p in profile.get("projects") or []:
        if isinstance(p, dict):
            add(p.get("name"), _s(p.get("description")), _list(p.get("tech") or p.get("skills")), _s(p.get("url")))
        elif _s(p):
            add(p, "", [])
    for e in snapshot.get("experience") or []:
        if not isinstance(e, dict) or not _s(e.get("title")):
            continue
        name = _s(e.get("title")) + (f" at {_s(e.get('company'))}" if _s(e.get("company")) else "")
        bullets = "; ".join(_list(e.get("bullets"))[:4])
        add(name, bullets, [], kind="role")
    return out


# ─── GitHub ─────────────────────────────────────────────────────────────────

def fetch_github_repos(username: str, http=requests) -> dict:
    """Public, non-fork repos sorted by last push. Returns {status, repos|message}."""
    username = normalize_github_username(username)
    if not username:
        return {"status": "error", "message": "Set a valid GitHub username in Social Studio settings."}
    with _gh_lock:
        hit = _gh_cache.get(username.lower())
        if hit and time.monotonic() - hit[0] < _GH_TTL_S:
            return {"status": "ok", "repos": list(hit[1]), "cached": True}
    try:
        r = http.get(f"{GITHUB_API}/users/{username}/repos",
                     params={"sort": "pushed", "per_page": 30, "type": "owner"},
                     headers={"Accept": "application/vnd.github+json", "User-Agent": "coolkit-social-studio"},
                     timeout=15)
    except requests.RequestException as e:
        return {"status": "error", "message": f"GitHub unreachable: {e.__class__.__name__}"}
    if r.status_code in (403, 429) and (r.headers.get("X-RateLimit-Remaining") == "0" or r.status_code == 429):
        reset = r.headers.get("X-RateLimit-Reset")
        wait = ""
        if reset and reset.isdigit():
            wait = f" Try again in about {max(1, int((int(reset) - time.time()) / 60))} min."
        return {"status": "error", "code": "rate_limited", "message": "GitHub rate limit reached for this server." + wait}
    if r.status_code == 404:
        return {"status": "error", "message": f"GitHub user '{username}' not found."}
    if r.status_code != 200:
        return {"status": "error", "message": f"GitHub returned HTTP {r.status_code}."}
    repos = []
    for repo in r.json() or []:
        if not isinstance(repo, dict) or repo.get("fork") or repo.get("archived") or repo.get("private"):
            continue
        repos.append({
            "full_name": _s(repo.get("full_name")), "name": _s(repo.get("name")),
            "description": _s(repo.get("description")), "language": _s(repo.get("language")),
            "topics": _list(repo.get("topics")), "url": _s(repo.get("html_url")),
            "pushed_at": _s(repo.get("pushed_at")),
        })
    with _gh_lock:
        _gh_cache[username.lower()] = (time.monotonic(), repos)
    return {"status": "ok", "repos": repos}


def github_candidates(username: str, http=requests) -> tuple[list[dict], str]:
    res = fetch_github_repos(username, http=http)
    if res["status"] != "ok":
        return [], res["message"]
    out = []
    for repo in res["repos"]:
        lines = [f"GitHub repository: {repo['name']}"]
        if repo["description"]:
            lines.append(f"Description: {repo['description']}")
        if repo["language"]:
            lines.append(f"Main language: {repo['language']}")
        if repo["topics"]:
            lines.append(f"Topics: {', '.join(repo['topics'])}")
        lines.append(f"Link: {repo['url']}")
        out.append({"source_type": "github", "source_ref": f"github:{repo['full_name'].lower()}",
                    "topic": repo["name"], "text": "\n".join(lines)})
    return out, ""


# ─── Manual / study notes ───────────────────────────────────────────────────

def manual_candidate(text: str, source_type: str = "study") -> dict | None:
    text = _s(text)[:4000]
    if not text:
        return None
    digest = hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:16]
    first = text.splitlines()[0][:80]
    label = "Study note" if source_type == "study" else "Note"
    return {"source_type": source_type, "source_ref": f"{source_type}:{digest}",
            "topic": first, "text": f"{label} written by the user:\n{text}"}


# ─── Selection ──────────────────────────────────────────────────────────────

def covered_refs(conn) -> set[str]:
    """Refs already drafted (any status except rejected, so rejected topics can return)."""
    rows = conn.execute(
        "SELECT source_ref FROM social_posts WHERE source_ref IS NOT NULL AND status != 'rejected'").fetchall()
    return {r[0] for r in rows}


def pick_uncovered(candidates: list[dict], covered: set[str]) -> dict | None:
    for c in candidates:
        if c["source_ref"] not in covered:
            return c
    return None
