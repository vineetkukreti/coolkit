"""Social Studio: draft -> (human approval) -> Instagram.

APPROVAL GATE: drafts are created automatically, but `publish_post` refuses any
row whose status was not set to `approved` / `scheduled` by a user action
(`approve_post`, `schedule_post`). Editing an approved/scheduled post sends it
back to `draft`. Auto-drafting only ever inserts `draft` rows.

Per-user: posts live in the user's own DB (db.init_db via current_user_id), media
under data/users/<id>/social/<post_id>/, settings + encrypted token in the user's
`user_settings` row `social_studio`.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import db
import user_settings as us
from services import social_generator as gen
from services import social_render as render
from services import social_sources as sources
from services import social_publish as graph

log = logging.getLogger("social_studio")

SETTINGS_KEY = "social_studio"
KINDS = ("image", "carousel", "reel")
SOURCE_TYPES = ("project", "study", "github", "manual")
STATUSES = ("draft", "approved", "scheduled", "published", "failed", "rejected")
EDITABLE = ("draft", "failed", "approved", "scheduled")
PUBLISH_LIMIT_24H = 25
MAX_AUTO_PER_WEEK = 7

_DEFAULTS = {
    "ig_user_id": "",
    "ig_token_enc": "",
    "ig_username": "",
    "public_media_base_url": "",
    "github_username": "",
    "auto_draft_enabled": False,
    "auto_draft_per_week": 2,
    "auto_draft_kind": "carousel",
    "last_auto_draft_at": "",
}

# Posts currently being published, keyed by (uid, post_id) so two triggers
# (approve click + scheduler tick) can never publish the same row twice.
_publishing: set = set()
_publishing_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ─── Settings ───────────────────────────────────────────────────────────────

def get_settings() -> dict:
    stored = us.get_setting(SETTINGS_KEY)
    out = dict(_DEFAULTS)
    if isinstance(stored, dict):
        out.update({k: v for k, v in stored.items() if k in _DEFAULTS})
    if not out["github_username"]:
        out["github_username"] = sources.normalize_github_username((us.get_profile() or {}).get("github", ""))
    return out


def ig_token() -> str:
    return us.decrypt(get_settings().get("ig_token_enc") or "")


def public_settings() -> dict:
    s = get_settings()
    token = ig_token()
    return {
        "ig_user_id": s["ig_user_id"],
        "ig_username": s["ig_username"],
        "ig_token_set": bool(token),
        "ig_token_masked": us.mask(token),
        "public_media_base_url": s["public_media_base_url"],
        "github_username": s["github_username"],
        "auto_draft_enabled": bool(s["auto_draft_enabled"]),
        "auto_draft_per_week": int(s["auto_draft_per_week"] or 0),
        "auto_draft_kind": s["auto_draft_kind"],
        "last_auto_draft_at": s["last_auto_draft_at"],
        "graph_version": graph.GRAPH_VERSION,
        "ffmpeg_available": bool(render.ffmpeg_path()),
    }


def save_settings(updates: dict) -> dict:
    if not isinstance(updates, dict):
        return {"status": "error", "message": "Invalid payload"}
    s = get_settings()
    errors = []
    if "ig_user_id" in updates:
        v = str(updates["ig_user_id"] or "").strip()
        if v and not v.isdigit():
            errors.append("Instagram user ID must be numeric (the IG Business/Creator account ID, not your @handle).")
        elif v != s["ig_user_id"]:
            s["ig_user_id"], s["ig_username"] = v, ""
    if updates.get("ig_token") is not None:
        tok = str(updates["ig_token"]).strip()
        if tok and (len(tok) < 20 or len(tok) > 1000 or any(c.isspace() for c in tok)):
            errors.append("Access token looks malformed.")
        else:
            s["ig_token_enc"] = us.encrypt(tok) if tok else ""
            s["ig_username"] = ""
    if "public_media_base_url" in updates:
        v = str(updates["public_media_base_url"] or "").strip().rstrip("/")
        if v and (not v.startswith("https://") or len(v) > 300 or " " in v):
            errors.append("Public media base URL must start with https:// (Instagram only downloads over HTTPS).")
        else:
            s["public_media_base_url"] = v
    if "github_username" in updates:
        raw = str(updates["github_username"] or "").strip()
        v = sources.normalize_github_username(raw)
        if raw and not v:
            errors.append("GitHub username is not valid.")
        else:
            s["github_username"] = v
    if "auto_draft_enabled" in updates:
        s["auto_draft_enabled"] = bool(updates["auto_draft_enabled"])
    if "auto_draft_per_week" in updates:
        try:
            n = int(updates["auto_draft_per_week"])
            if not 1 <= n <= MAX_AUTO_PER_WEEK:
                raise ValueError
            s["auto_draft_per_week"] = n
        except (TypeError, ValueError):
            errors.append(f"Drafts per week must be 1-{MAX_AUTO_PER_WEEK}.")
    if "auto_draft_kind" in updates:
        if updates["auto_draft_kind"] not in KINDS:
            errors.append("Auto-draft kind must be image, carousel or reel.")
        else:
            s["auto_draft_kind"] = updates["auto_draft_kind"]
    if errors:
        return {"status": "error", "message": " ".join(errors), "errors": errors}
    us.set_setting(SETTINGS_KEY, s)
    return {"status": "ok", "settings": public_settings()}


def test_connection(http=None) -> dict:
    s = get_settings()
    token = ig_token()
    if not s["ig_user_id"] or not token:
        return {"status": "error", "code": "not_configured",
                "message": "Add your Instagram user ID and long-lived access token first."}
    try:
        info = graph.test_connection(s["ig_user_id"], token, **({"http": http} if http else {}))
    except graph.PublishError as e:
        return {"status": "error", "message": str(e)}
    s["ig_username"] = info.get("username", "")
    us.set_setting(SETTINGS_KEY, s)
    return {"status": "ok", "message": f"Connected as @{info.get('username', '?')}", "username": info.get("username", "")}


# ─── Storage ────────────────────────────────────────────────────────────────

def media_root() -> Path:
    uid = db.current_user_id.get()
    base = (db.USERS_DIR / str(uid)) if uid is not None else db.DB_PATH.parent
    return base / "social"


def post_dir(post_id: int) -> Path:
    return media_root() / str(int(post_id))


def _row_to_post(row) -> dict:
    d = dict(row)
    for k in ("hashtags", "slides", "media_paths"):
        try:
            d[k] = json.loads(d.get(k) or "[]")
        except (TypeError, ValueError):
            d[k] = []
    d.pop("source_text", None)
    d.pop("media_token", None)   # never expose; public URLs are built server-side
    return d


def _get_row(conn, post_id: int):
    return conn.execute("SELECT * FROM social_posts WHERE id = ?", (post_id,)).fetchone()


def list_posts(status: str = "") -> list[dict]:
    conn = db.init_db()
    try:
        if status:
            rows = conn.execute("SELECT * FROM social_posts WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM social_posts ORDER BY id DESC LIMIT 200").fetchall()
        return [_row_to_post(r) for r in rows]
    finally:
        conn.close()


def get_post(post_id: int) -> dict | None:
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        return _row_to_post(row) if row else None
    finally:
        conn.close()


def _update(conn, post_id: int, **fields):
    fields["updated_at"] = _iso(_now())
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE social_posts SET {cols} WHERE id = ?", (*fields.values(), post_id))
    conn.commit()


def _render_for(post_id: int, kind: str, slides: list[str]) -> tuple[list[str], str]:
    """Render media; returns (file names, error)."""
    out = post_dir(post_id)
    if out.exists():
        for f in out.iterdir():
            if f.is_file():
                f.unlink()
    footer = ""
    s = get_settings()
    if s.get("ig_username"):
        footer = f"@{s['ig_username']}"
    try:
        if kind == "reel":
            return render.render_reel(slides, out, footer=footer), ""
        return render.render_images(slides, out, footer=footer), ""
    except render.RenderError as e:
        return [], str(e)
    except Exception as e:
        log.exception("social render failed")
        return [], f"Rendering failed: {e}"


# ─── Sources + generation ───────────────────────────────────────────────────

def sources_preview(http=None) -> dict:
    conn = db.init_db()
    try:
        covered = sources.covered_refs(conn)
    finally:
        conn.close()
    projects = sources.project_candidates()
    gh_user = get_settings()["github_username"]
    gh, gh_err = ([], "Set your GitHub username to use repos as a source.") if not gh_user else \
        sources.github_candidates(gh_user, **({"http": http} if http else {}))

    def view(items):
        return [{"source_ref": c["source_ref"], "topic": c["topic"], "covered": c["source_ref"] in covered}
                for c in items]
    return {"status": "ok", "projects": view(projects), "github": view(gh), "github_error": gh_err,
            "github_username": gh_user}


def _pick_candidate(source_type: str, text: str = "", source_ref: str = "", http=None) -> tuple[dict | None, str]:
    if source_type in ("study", "manual"):
        c = sources.manual_candidate(text, source_type)
        return (c, "") if c else (None, "Type a note to turn into a post.")
    conn = db.init_db()
    try:
        covered = sources.covered_refs(conn)
    finally:
        conn.close()
    if source_type == "project":
        items, err = sources.project_candidates(), ""
        if not items:
            return None, "No projects found. Add projects to your profile or import your LinkedIn profile in Documents."
    else:
        user = get_settings()["github_username"]
        if not user:
            return None, "Set your GitHub username in Social Studio settings first."
        items, err = sources.github_candidates(user, **({"http": http} if http else {}))
        if err:
            return None, err
        if not items:
            return None, "No public, non-fork repositories found for that GitHub user."
    if source_ref:
        match = next((c for c in items if c["source_ref"] == source_ref), None)
        return (match, "") if match else (None, "That source item no longer exists.")
    c = sources.pick_uncovered(items, covered)
    return (c, "") if c else (None, "Every item from this source already has a post. Pick one explicitly or add a note.")


def generate(source_type: str, kind: str, text: str = "", source_ref: str = "", llm=None, http=None) -> dict:
    """Create a DRAFT post. Never publishes."""
    if source_type not in SOURCE_TYPES:
        return {"status": "error", "message": f"source_type must be one of {', '.join(SOURCE_TYPES)}"}
    if kind not in KINDS:
        return {"status": "error", "message": f"kind must be one of {', '.join(KINDS)}"}
    if kind == "reel" and not render.ffmpeg_path():
        return {"status": "error", "code": "ffmpeg_missing",
                "message": "Reels need ffmpeg on the server. Install it, or generate an image or carousel post."}
    cand, err = _pick_candidate(source_type, text, source_ref, http=http)
    if not cand:
        return {"status": "error", "message": err}
    draft = gen.generate_draft(cand, kind, llm=llm)
    conn = db.init_db()
    try:
        now = _iso(_now())
        cur = conn.execute(
            "INSERT INTO social_posts (platform, kind, source_type, source_ref, topic, source_text, caption, "
            "hashtags, slides, media_paths, status, created_at, updated_at) "
            "VALUES ('instagram', ?, ?, ?, ?, ?, ?, ?, ?, '[]', 'draft', ?, ?)",
            (kind, cand["source_type"], cand["source_ref"], cand["topic"][:200], cand["text"], draft["caption"],
             json.dumps(draft["hashtags"]), json.dumps(draft["slides"]), now, now))
        conn.commit()
        post_id = cur.lastrowid
        names, render_err = _render_for(post_id, kind, draft["slides"])
        _update(conn, post_id, media_paths=json.dumps(names), error=render_err or None)
        post = _row_to_post(_get_row(conn, post_id))
    finally:
        conn.close()
    return {"status": "ok", "post": post, "engine": draft.get("engine"),
            "fallback_reason": draft.get("fallback_reason", ""), "render_error": render_err}


def edit_post(post_id: int, updates: dict) -> dict:
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        if not row:
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        if row["status"] not in EDITABLE:
            return {"status": "error", "message": f"A {row['status']} post can't be edited."}
        fields = {}
        if "caption" in updates:
            cap = str(updates["caption"] or "").strip()
            if not cap:
                return {"status": "error", "message": "Caption can't be empty."}
            if len(cap) > gen.CAPTION_MAX:
                return {"status": "error", "message": f"Caption must be under {gen.CAPTION_MAX} characters."}
            fields["caption"] = cap
        if "hashtags" in updates:
            tags = gen.clean_hashtags(updates["hashtags"])
            if len(tags) > 30:
                return {"status": "error", "message": "Instagram allows at most 30 hashtags."}
            fields["hashtags"] = json.dumps(tags)
        slides = None
        if "slides" in updates:
            slides = [str(s).strip()[: gen.SLIDE_CHARS] for s in (updates["slides"] or []) if str(s).strip()]
            n_min = 2 if row["kind"] == "carousel" else 1
            n_max = 1 if row["kind"] == "image" else gen.SLIDES_MAX
            if not n_min <= len(slides) <= n_max:
                return {"status": "error", "message": f"A {row['kind']} needs {n_min}-{n_max} slides."}
            fields["slides"] = json.dumps(slides)
        if not fields:
            return {"status": "error", "message": "Nothing to update."}
        # Any edit invalidates a previous approval: the user must approve the new content.
        fields.update(status="draft", scheduled_at=None, approved_at=None, media_token=None, error=None)
        _update(conn, post_id, **fields)
        render_err = ""
        if slides is not None:
            names, render_err = _render_for(post_id, row["kind"], slides)
            _update(conn, post_id, media_paths=json.dumps(names), error=render_err or None)
        return {"status": "ok", "post": _row_to_post(_get_row(conn, post_id)), "render_error": render_err}
    finally:
        conn.close()


def reject_post(post_id: int) -> dict:
    return _set_simple_status(post_id, "rejected", allowed=("draft", "failed", "approved", "scheduled"))


def _set_simple_status(post_id: int, status: str, allowed) -> dict:
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        if not row:
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        if row["status"] not in allowed:
            return {"status": "error", "message": f"A {row['status']} post can't be {status}."}
        _update(conn, post_id, status=status, scheduled_at=None, approved_at=None, media_token=None)
        return {"status": "ok", "post": _row_to_post(_get_row(conn, post_id))}
    finally:
        conn.close()


def delete_post(post_id: int) -> dict:
    conn = db.init_db()
    try:
        if not _get_row(conn, post_id):
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        conn.execute("DELETE FROM social_posts WHERE id = ?", (post_id,))
        conn.commit()
    finally:
        conn.close()
    d = post_dir(post_id)
    if d.exists():
        for f in d.iterdir():
            if f.is_file():
                f.unlink()
        d.rmdir()
    return {"status": "ok", "message": "Deleted"}


# ─── Approval + publishing ──────────────────────────────────────────────────

def publish_readiness() -> str:
    """'' if publishing is configured, else an actionable message."""
    s = get_settings()
    if not s["ig_user_id"] or not ig_token():
        return "Connect Instagram first: add your IG user ID and long-lived access token in Social Studio settings."
    if not s["public_media_base_url"]:
        return ("Set a public media base URL (an https:// address where this server is reachable, e.g. a tunnel "
                "or reverse proxy). Instagram downloads your images/video from it.")
    return ""


def _prepare_approval(conn, row, now: datetime) -> str:
    if row["status"] not in ("draft", "failed", "scheduled", "approved"):
        return f"A {row['status']} post can't be approved."
    names = json.loads(row["media_paths"] or "[]")
    if not names:
        return "This post has no rendered media. Edit the slides to re-render it."
    if row["kind"] == "carousel" and not 2 <= len([n for n in names if n.endswith('.png')]) <= 10:
        return "A carousel needs 2-10 slides."
    return publish_readiness()


def approve_post(post_id: int, background: bool = True) -> dict:
    """USER ACTION: approve and publish now."""
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        if not row:
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        err = _prepare_approval(conn, row, _now())
        if err:
            return {"status": "error", "message": err}
        if publishes_last_24h(conn) >= PUBLISH_LIMIT_24H:
            return {"status": "error", "message": "Instagram allows 25 API posts per 24 hours; schedule this one for later."}
        _update(conn, post_id, status="approved", approved_at=_iso(_now()), scheduled_at=None,
                media_token=row["media_token"] or _new_token(), error=None)
    finally:
        conn.close()
    uid = db.current_user_id.get()
    if background:
        from worker_ctx import run_with_user
        threading.Thread(target=run_with_user(uid, publish_post, post_id), daemon=True,
                         name=f"social-publish-{post_id}").start()
        return {"status": "ok", "message": "Approved. Publishing to Instagram…", "post": get_post(post_id)}
    res = publish_post(post_id)
    return {**res, "post": get_post(post_id)}


def schedule_post(post_id: int, when: str) -> dict:
    """USER ACTION: approve for publishing at `when` (ISO 8601; naive = UTC)."""
    dt = _parse_dt(when)
    if not dt:
        return {"status": "error", "message": "Pick a valid date and time."}
    if dt < _now() - timedelta(minutes=1):
        return {"status": "error", "message": "Scheduled time is in the past."}
    if dt > _now() + timedelta(days=75):
        return {"status": "error", "message": "Schedule at most 75 days ahead."}
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        if not row:
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        err = _prepare_approval(conn, row, _now())
        if err:
            return {"status": "error", "message": err}
        _update(conn, post_id, status="scheduled", scheduled_at=_iso(dt), approved_at=_iso(_now()),
                media_token=row["media_token"] or _new_token(), error=None)
        return {"status": "ok", "message": "Scheduled", "post": _row_to_post(_get_row(conn, post_id))}
    finally:
        conn.close()


def _new_token() -> str:
    uid = db.current_user_id.get()
    return f"{uid if uid is not None else 0}-{secrets.token_urlsafe(24)}"


def publishes_last_24h(conn) -> int:
    since = _iso(_now() - timedelta(hours=24))
    return conn.execute("SELECT COUNT(*) FROM social_posts WHERE status = 'published' AND published_at >= ?",
                        (since,)).fetchone()[0]


def public_media_urls(row, base_url: str) -> tuple[list[str], str]:
    names = json.loads(row["media_paths"] or "[]")
    base = f"{base_url.rstrip('/')}/api/social/public/{row['media_token']}"
    if row["kind"] == "reel":
        video = next((n for n in names if n.endswith(".mp4")), None)
        cover = next((n for n in names if n.endswith(".png")), None)
        return ([f"{base}/{video}"] if video else []), (f"{base}/{cover}" if cover else "")
    return [f"{base}/{n}" for n in names if n.endswith(".png")], ""


def publish_post(post_id: int, http=None, sleep=None) -> dict:
    """Publish ONE post. Refuses anything not approved by a user (the gate)."""
    uid = db.current_user_id.get()
    key = (uid, int(post_id))
    with _publishing_lock:
        if key in _publishing:
            return {"status": "error", "message": "This post is already being published."}
        _publishing.add(key)
    conn = db.init_db()
    try:
        row = _get_row(conn, post_id)
        if not row:
            return {"status": "error", "code": "not_found", "message": "Post not found"}
        status = row["status"]
        if status not in ("approved", "scheduled") or not row["approved_at"]:
            return {"status": "error", "code": "not_approved",
                    "message": "Only posts you approved or scheduled can be published."}
        if status == "scheduled":
            due = _parse_dt(row["scheduled_at"])
            if not due or due > _now():
                return {"status": "error", "code": "not_due", "message": "This post is scheduled for later."}
        err = publish_readiness()
        if not err and publishes_last_24h(conn) >= PUBLISH_LIMIT_24H:
            err = "Instagram's limit of 25 API posts per 24 hours was reached."
        if err:
            _update(conn, post_id, status="failed", error=err)
            return {"status": "error", "message": err}
        s = get_settings()
        urls, cover = public_media_urls(row, s["public_media_base_url"])
        caption = gen.finalize_caption(row["caption"] or "", json.loads(row["hashtags"] or "[]"))
        kwargs = {}
        if http is not None:
            kwargs["http"] = http
        if sleep is not None:
            kwargs["sleep"] = sleep
        try:
            res = graph.publish_media(s["ig_user_id"], ig_token(), row["kind"], urls, caption, cover_url=cover, **kwargs)
        except graph.PublishError as e:
            _update(conn, post_id, status="failed", error=str(e))
            return {"status": "error", "message": str(e)}
        except Exception as e:
            log.exception("social publish crashed")
            _update(conn, post_id, status="failed", error=f"Unexpected error: {e.__class__.__name__}")
            return {"status": "error", "message": "Unexpected error while publishing."}
        _update(conn, post_id, status="published", published_at=_iso(_now()), ig_media_id=res["ig_media_id"],
                permalink=res.get("permalink", ""), error=None, media_token=None)
        return {"status": "ok", "message": "Published", "ig_media_id": res["ig_media_id"], "permalink": res.get("permalink", "")}
    finally:
        conn.close()
        with _publishing_lock:
            _publishing.discard(key)


# ─── Media serving ──────────────────────────────────────────────────────────

def media_file_for(post_id: int, name: str) -> Path | None:
    """Authenticated preview (current user's own post, any status)."""
    post = get_post(post_id)
    if not post or name not in post["media_paths"]:
        return None
    p = post_dir(post_id) / name
    return p if p.is_file() else None


def public_media_file(token: str, name: str) -> Path | None:
    """Unauthenticated, token-scoped lookup. Only approved/scheduled posts are served.
    Sets the user context from the token prefix; caller must reset it."""
    try:
        uid_part, _ = token.split("-", 1)
        uid = int(uid_part)
    except (ValueError, AttributeError):
        return None
    if len(token) < 30 or "/" in name or ".." in name:
        return None
    ctx = db.current_user_id.set(uid)
    try:
        conn = db.init_db()
        try:
            row = conn.execute("SELECT * FROM social_posts WHERE media_token = ? AND status IN ('approved','scheduled')",
                               (token,)).fetchone()
        finally:
            conn.close()
        if not row or not secrets.compare_digest(row["media_token"] or "", token):
            return None
        if name not in json.loads(row["media_paths"] or "[]"):
            return None
        p = post_dir(row["id"]) / name
        return p if p.is_file() else None
    finally:
        db.current_user_id.reset(ctx)


# ─── Scheduler ──────────────────────────────────────────────────────────────

scheduler_state = {"running": False, "last_tick": None, "last_error": None, "published": 0, "drafted": 0}
_sched_lock = threading.Lock()
_scheduler_started = False
TICK_S = 60


def due_post_ids(conn, now: datetime | None = None) -> list[int]:
    now = now or _now()
    rows = conn.execute("SELECT id, scheduled_at FROM social_posts WHERE status = 'scheduled' "
                        "AND approved_at IS NOT NULL ORDER BY scheduled_at").fetchall()
    return [r["id"] for r in rows if (_parse_dt(r["scheduled_at"]) or now + timedelta(days=1)) <= now]


def _auto_draft_due(s: dict, now: datetime) -> bool:
    if not s.get("auto_draft_enabled"):
        return False
    per_week = max(1, min(MAX_AUTO_PER_WEEK, int(s.get("auto_draft_per_week") or 1)))
    last = _parse_dt(s.get("last_auto_draft_at") or "")
    return last is None or now - last >= timedelta(days=7) / per_week


def _auto_draft_once(s: dict, llm=None, http=None) -> dict:
    """Create ONE draft from the next uncovered project or repo. Drafts only."""
    kind = s.get("auto_draft_kind") if s.get("auto_draft_kind") in KINDS else "carousel"
    if kind == "reel" and not render.ffmpeg_path():
        kind = "carousel"
    res = {"status": "error", "message": "no sources"}
    for source_type in ("project", "github"):
        res = generate(source_type, kind, llm=llm, http=http)
        if res["status"] == "ok":
            break
    s = get_settings()
    s["last_auto_draft_at"] = _iso(_now())   # advance even on failure: no tight retry loop
    us.set_setting(SETTINGS_KEY, s)
    return res


def run_tick_for_current_user(now: datetime | None = None, http=None, sleep=None, llm=None) -> dict:
    now = now or _now()
    out = {"published": 0, "failed": 0, "drafted": 0}
    conn = db.init_db()
    try:
        due = due_post_ids(conn, now)
    finally:
        conn.close()
    for pid in due:
        res = publish_post(pid, http=http, sleep=sleep)
        out["published" if res["status"] == "ok" else "failed"] += 1
    s = get_settings()
    if _auto_draft_due(s, now):
        if _auto_draft_once(s, llm=llm, http=http)["status"] == "ok":
            out["drafted"] += 1
    return out


def _all_user_ids() -> list[int]:
    try:
        conn = db.init_auth_db()
        try:
            return [r[0] for r in conn.execute("SELECT id FROM users ORDER BY id").fetchall()]
        finally:
            conn.close()
    except Exception:
        return []


def _user_has_social(uid: int) -> bool:
    """Skip users who never opened Social Studio (avoids creating DB files)."""
    return (db.USERS_DIR / str(uid) / "data.db").exists()


def run_tick(now: datetime | None = None) -> dict:
    total = {"published": 0, "failed": 0, "drafted": 0}
    for uid in _all_user_ids():
        if not _user_has_social(uid):
            continue
        token = db.current_user_id.set(uid)
        try:
            res = run_tick_for_current_user(now)
            for k in total:
                total[k] += res[k]
        except Exception as e:
            log.exception("social scheduler failed for user %s", uid)
            with _sched_lock:
                scheduler_state["last_error"] = f"user {uid}: {e.__class__.__name__}"
        finally:
            db.current_user_id.reset(token)
    with _sched_lock:
        scheduler_state["last_tick"] = _iso(_now())
        scheduler_state["published"] += total["published"]
        scheduler_state["drafted"] += total["drafted"]
    return total


def _loop():
    while True:
        time.sleep(TICK_S)
        try:
            run_tick()
        except Exception as e:
            with _sched_lock:
                scheduler_state["last_error"] = str(e)[:200]


def start_scheduler():
    global _scheduler_started
    with _sched_lock:
        if _scheduler_started or os.getenv("COOLKIT_SOCIAL_SCHEDULER", "1") == "0":
            return
        _scheduler_started = True
        scheduler_state["running"] = True
    threading.Thread(target=_loop, daemon=True, name="social-scheduler").start()
    print("[social] scheduler started (checks every minute)")


def get_scheduler_status() -> dict:
    with _sched_lock:
        return dict(scheduler_state)
