"""Social Studio: generator, rendering, Graph API publish (mocked), approval gate,
scheduler, per-user isolation and token masking. No real network is used.

Run from the repo root: pytest tests/test_social_studio.py -q
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

import db
from services import social_generator as gen
from services import social_render as render
from services import social_studio as studio
from services import social_publish as graph

TOKEN = "EAAG" + "x" * 60 + "LAST"


@pytest.fixture(autouse=True)
def _no_scheduler(monkeypatch):
    monkeypatch.setenv("COOLKIT_SOCIAL_SCHEDULER", "0")


# ─── Fake HTTP for the Graph API ─────────────────────────────────────────────

class FakeResp:
    def __init__(self, body, status=200, headers=None):
        self._body, self.status_code, self.headers = body, status, headers or {}

    def json(self):
        return self._body


class FakeGraph:
    def __init__(self, statuses=("FINISHED",), fail_publish=False):
        self.calls, self._n, self._statuses, self.fail_publish = [], 0, list(statuses), fail_publish

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, dict(data or {})))
        if url.endswith("/media_publish"):
            if self.fail_publish:
                return FakeResp({"error": {"message": f"bad token {TOKEN}", "code": 190}}, 400)
            return FakeResp({"id": "IGMEDIA1"})
        self._n += 1
        return FakeResp({"id": f"C{self._n}"})

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, dict(params or {})))
        fields = (params or {}).get("fields", "")
        if "status_code" in fields:
            st = self._statuses.pop(0) if len(self._statuses) > 1 else self._statuses[0]
            return FakeResp({"status_code": st})
        if fields == "permalink":
            return FakeResp({"permalink": "https://www.instagram.com/p/abc/"})
        if fields == "username":
            return FakeResp({"username": "tester", "id": "1789"})
        return FakeResp({})


def fake_llm_ok(prompt, system_prompt="", **kw):
    return '```json\n{"caption": "Built a tiny RAG demo\\n\\nIt answers questions over my notes.",' \
           ' "hashtags": ["#rag", "llm", "#python", "#ai", "#buildinpublic", "#rag"],' \
           ' "slides": ["Built a tiny RAG demo", "Notes in, answers out", "Stack: Python"],}\n```'


def fake_llm_invented(prompt, system_prompt="", **kw):
    return json.dumps({"caption": "Cut latency by 73% for 10000 users", "hashtags": ["#ai"] * 6,
                       "slides": ["73% faster", "10000 users"]})


def fake_llm_down(*a, **kw):
    raise ValueError("Neither NVIDIA_API_KEY nor GEMINI_API_KEY is configured")


CAND = {"source_type": "manual", "source_ref": "manual:x", "topic": "RAG demo",
        "text": "Note written by the user:\nBuilt a tiny RAG demo over my notes in Python."}


# ─── Generator ───────────────────────────────────────────────────────────────

def test_generator_parses_and_repairs_json():
    d = gen.generate_draft(CAND, "carousel", llm=fake_llm_ok)
    assert d["engine"] == "ai"
    assert d["caption"].splitlines()[0] == "Built a tiny RAG demo"
    assert d["hashtags"][:2] == ["#rag", "#llm"]          # '#' added, dupes removed
    assert len(set(map(str.lower, d["hashtags"]))) == len(d["hashtags"])
    assert gen.HASHTAGS_MIN <= len(d["hashtags"]) <= gen.HASHTAGS_MAX
    assert 2 <= len(d["slides"]) <= 7


def test_generator_image_kind_keeps_one_slide():
    assert len(gen.generate_draft(CAND, "image", llm=fake_llm_ok)["slides"]) == 1


def test_generator_rejects_invented_metrics():
    d = gen.generate_draft(CAND, "carousel", llm=fake_llm_invented)
    assert d["engine"] == "template"
    assert "numbers" in d["fallback_reason"]
    assert "73" not in d["caption"] and "10000" not in json.dumps(d["slides"])


def test_generator_falls_back_when_llm_down_or_garbage():
    for llm in (fake_llm_down, lambda *a, **k: "sorry, no JSON here"):
        d = gen.generate_draft(CAND, "carousel", llm=llm)
        assert d["engine"] == "template" and d["fallback_reason"]
        assert d["caption"] and 2 <= len(d["slides"]) <= 7
        assert 5 <= len(d["hashtags"]) <= 15


def test_finalize_caption_respects_limit():
    out = gen.finalize_caption("x" * 5000, ["#a", "#b"])
    assert len(out) <= 2200 and out.endswith("#a #b")


# ─── Rendering ───────────────────────────────────────────────────────────────

def test_render_images_dimensions(tmp_path):
    long = "A very long slide " * 40 + "https://example.com/" + "y" * 200
    names = render.render_images(["Hook line", long], tmp_path)
    assert names == ["slide_1.png", "slide_2.png"]
    for n in names:
        with Image.open(tmp_path / n) as im:
            assert im.size == (1080, 1350) and im.format == "PNG"


def test_render_reel_missing_ffmpeg_is_clear(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "ffmpeg_path", lambda: None)
    with pytest.raises(render.RenderError, match="ffmpeg is not installed"):
        render.render_reel(["a", "b"], tmp_path)


@pytest.mark.skipif(not render.ffmpeg_path(), reason="ffmpeg not installed")
def test_render_reel_real_ffmpeg(tmp_path):
    names = render.render_reel(["one", "two"], tmp_path)
    assert names[0] == "reel.mp4" and (tmp_path / "reel.mp4").stat().st_size > 1000
    with Image.open(tmp_path / names[1]) as im:
        assert im.size == (1080, 1920)


# ─── Graph API publish (mocked) ──────────────────────────────────────────────

def test_publish_carousel_flow():
    http = FakeGraph()
    res = graph.publish_media("1789", TOKEN, "carousel", ["https://h/a.png", "https://h/b.png"], "cap",
                              http=http, sleep=lambda s: None)
    assert res == {"ig_media_id": "IGMEDIA1", "permalink": "https://www.instagram.com/p/abc/"}
    posts = [c for c in http.calls if c[0] == "POST"]
    assert posts[0][1] == f"{graph.GRAPH_BASE}/1789/media" and posts[0][2]["is_carousel_item"] == "true"
    parent = posts[2][2]
    assert parent["media_type"] == "CAROUSEL" and parent["children"] == "C1,C2"
    assert posts[-1][1].endswith("/media_publish") and posts[-1][2]["creation_id"] == "C3"


def test_publish_reel_polls_until_finished():
    http = FakeGraph(statuses=["IN_PROGRESS", "IN_PROGRESS", "FINISHED"])
    res = graph.publish_media("1789", TOKEN, "reel", ["https://h/r.mp4"], "cap", http=http, sleep=lambda s: None)
    assert res["ig_media_id"] == "IGMEDIA1"
    assert http.calls[0][2]["media_type"] == "REELS" and http.calls[0][2]["video_url"] == "https://h/r.mp4"
    assert sum(1 for c in http.calls if "status_code" in c[2].get("fields", "")) == 3


def test_publish_reel_error_status_fails():
    with pytest.raises(graph.PublishError, match="ERROR"):
        graph.publish_media("1789", TOKEN, "reel", ["https://h/r.mp4"], "c",
                            http=FakeGraph(statuses=["ERROR"]), sleep=lambda s: None)


def test_publish_error_scrubs_token():
    with pytest.raises(graph.PublishError) as e:
        graph.publish_media("1789", TOKEN, "image", ["https://h/a.png"], "c",
                            http=FakeGraph(fail_publish=True), sleep=lambda s: None)
    assert TOKEN not in str(e.value) and "expired" in str(e.value)


def test_publish_requires_https():
    with pytest.raises(graph.PublishError, match="HTTPS"):
        graph.publish_media("1", TOKEN, "image", ["http://h/a.png"], "c", http=FakeGraph())


# ─── Service-level fixtures ─────────────────────────────────────────────────

@pytest.fixture
def user1(tmp_data):
    tok = db.current_user_id.set(101)
    yield 101
    db.current_user_id.reset(tok)


def _configure(base="https://media.example.org"):
    assert studio.save_settings({"ig_user_id": "1789", "ig_token": TOKEN, "public_media_base_url": base})["status"] == "ok"


def _draft(kind="carousel"):
    res = studio.generate("study", kind, text="Learned QLoRA today: 4-bit base model + LoRA adapters.",
                          llm=fake_llm_ok)
    assert res["status"] == "ok", res
    return res["post"]


def test_generate_creates_draft_with_media(user1):
    post = _draft()
    assert post["status"] == "draft" and post["media_paths"] == ["slide_1.png", "slide_2.png", "slide_3.png"]
    assert "media_token" not in post and "source_text" not in post
    path = studio.post_dir(post["id"]) / "slide_1.png"
    assert path.is_file() and str(db.USERS_DIR / "101") in str(path)


def test_publish_refuses_unapproved_posts(user1):
    _configure()
    post = _draft()
    http = FakeGraph()
    res = studio.publish_post(post["id"], http=http, sleep=lambda s: None)
    assert res["code"] == "not_approved" and http.calls == []
    assert studio.get_post(post["id"])["status"] == "draft"
    # Even rows forced to 'approved' without a user approval timestamp are refused.
    conn = db.init_db()
    conn.execute("UPDATE social_posts SET status='approved' WHERE id=?", (post["id"],)); conn.commit(); conn.close()
    assert studio.publish_post(post["id"], http=http)["code"] == "not_approved" and http.calls == []
    for status in ("rejected", "published", "failed"):
        conn = db.init_db()
        conn.execute("UPDATE social_posts SET status=?, approved_at='2020-01-01T00:00:00Z' WHERE id=?",
                     (status, post["id"])); conn.commit(); conn.close()
        assert studio.publish_post(post["id"], http=http)["code"] == "not_approved"
    assert http.calls == []


def test_approve_requires_config_and_public_url(user1):
    post = _draft()
    res = studio.approve_post(post["id"], background=False)
    assert res["status"] == "error" and "Connect Instagram" in res["message"]
    studio.save_settings({"ig_user_id": "1789", "ig_token": TOKEN})
    res = studio.approve_post(post["id"], background=False)
    assert "public media base URL" in res["message"]
    assert studio.get_post(post["id"])["status"] == "draft"


def test_approve_then_publish_and_public_media(user1, monkeypatch):
    _configure()
    post = _draft()
    http = FakeGraph()
    real_publish = studio.publish_post
    seen = {}

    def publish_with_fake(pid):
        # While approved, the public token URL must serve the file.
        conn = db.init_db()
        row = conn.execute("SELECT * FROM social_posts WHERE id=?", (pid,)).fetchone(); conn.close()
        urls, _ = studio.public_media_urls(row, "https://media.example.org")
        token = urls[0].split("/api/social/public/")[1].split("/")[0]
        seen["file"] = studio.public_media_file(token, "slide_1.png")
        seen["token"] = token
        return real_publish(pid, http=http, sleep=lambda s: None)

    monkeypatch.setattr(studio, "publish_post", publish_with_fake)
    res = studio.approve_post(post["id"], background=False)
    assert res["status"] == "ok", res
    assert seen["file"] and seen["file"].name == "slide_1.png"
    p = studio.get_post(post["id"])
    assert p["status"] == "published" and p["ig_media_id"] == "IGMEDIA1" and p["permalink"]
    # Caption sent to IG includes the hashtags; image URLs point at the public base.
    parent = next(c for c in http.calls if c[2].get("media_type") == "CAROUSEL")
    assert "#rag" in parent[2]["caption"]
    child = http.calls[0][2]["image_url"]
    assert child.startswith("https://media.example.org/api/social/public/")
    # After publishing, the token no longer serves media.
    assert studio.public_media_file(seen["token"], "slide_1.png") is None


def test_edit_resets_approval(user1):
    _configure()
    post = _draft()
    when = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert studio.schedule_post(post["id"], when)["status"] == "ok"
    res = studio.edit_post(post["id"], {"slides": ["New hook", "Second"]})
    assert res["status"] == "ok" and res["post"]["status"] == "draft" and res["post"]["scheduled_at"] is None
    assert res["post"]["media_paths"] == ["slide_1.png", "slide_2.png"]


def test_publish_failure_sets_failed_without_retry(user1):
    _configure()
    post = _draft("image")
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    conn = db.init_db()
    conn.execute("UPDATE social_posts SET status='scheduled', scheduled_at=?, approved_at=?, media_token='101-" + "t" * 32 + "' WHERE id=?",
                 (studio._iso(past), studio._iso(past), post["id"])); conn.commit(); conn.close()
    http = FakeGraph(fail_publish=True)
    out = studio.run_tick_for_current_user(http=http, sleep=lambda s: None)
    assert out["failed"] == 1
    p = studio.get_post(post["id"])
    assert p["status"] == "failed" and TOKEN not in p["error"]
    n = len(http.calls)
    studio.run_tick_for_current_user(http=http, sleep=lambda s: None)
    assert len(http.calls) == n   # failed posts are not retried


def test_scheduler_picks_only_due_scheduled_posts(user1):
    _configure()
    now = datetime.now(timezone.utc)
    ids = [_draft("image")["id"] for _ in range(4)]
    conn = db.init_db()
    rows = [("scheduled", now - timedelta(minutes=1), now),        # due
            ("scheduled", now + timedelta(hours=1), now),          # not yet
            ("draft", now - timedelta(minutes=1), None),           # never approved
            ("scheduled", now - timedelta(minutes=1), None)]       # no approval timestamp
    for pid, (st, at, appr) in zip(ids, rows):
        conn.execute("UPDATE social_posts SET status=?, scheduled_at=?, approved_at=? WHERE id=?",
                     (st, studio._iso(at), studio._iso(appr) if appr else None, pid))
    conn.commit()
    assert studio.due_post_ids(conn, now) == [ids[0]]
    conn.close()


def test_rate_limit_25_per_day(user1):
    _configure()
    conn = db.init_db()
    now = studio._iso(datetime.now(timezone.utc))
    for _ in range(25):
        conn.execute("INSERT INTO social_posts (status, published_at, media_paths) VALUES ('published', ?, '[]')", (now,))
    conn.commit(); conn.close()
    post = _draft("image")
    res = studio.approve_post(post["id"], background=False)
    assert res["status"] == "error" and "25" in res["message"]


def test_auto_draft_creates_drafts_only(user1):
    _configure()
    import user_settings as us
    us.save_profile({"projects": [{"name": "Tiny RAG", "description": "RAG demo over notes", "tech": ["Python"]}]})
    studio.save_settings({"auto_draft_enabled": True, "auto_draft_per_week": 3, "auto_draft_kind": "carousel"})
    http = FakeGraph()
    out = studio.run_tick_for_current_user(http=http, llm=fake_llm_ok)
    assert out["drafted"] == 1 and http.calls == []
    posts = studio.list_posts()
    assert len(posts) == 1 and posts[0]["status"] == "draft" and posts[0]["source_type"] == "project"
    # Cadence: not due again immediately.
    assert studio.run_tick_for_current_user(http=http, llm=fake_llm_ok)["drafted"] == 0


def test_sources_pick_uncovered(user1):
    import user_settings as us
    us.save_profile({"projects": [{"name": "Alpha", "description": "a"}, {"name": "Beta", "description": "b"}]})
    first = studio.generate("project", "image", llm=fake_llm_ok)["post"]
    second = studio.generate("project", "image", llm=fake_llm_ok)["post"]
    assert {first["topic"], second["topic"]} == {"Alpha", "Beta"}
    assert studio.generate("project", "image", llm=fake_llm_ok)["status"] == "error"


def test_github_rate_limit_message(user1):
    from services import social_sources as src
    src._gh_cache.clear()

    class H:
        def get(self, *a, **k):
            return FakeResp([], 403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "9999999999"})
    res = src.fetch_github_repos("octocat", http=H())
    assert res["code"] == "rate_limited"


def test_github_candidates_skip_forks(user1):
    from services import social_sources as src
    src._gh_cache.clear()

    class H:
        def get(self, *a, **k):
            return FakeResp([{"full_name": "u/a", "name": "a", "description": "demo", "fork": False, "html_url": "https://github.com/u/a"},
                             {"full_name": "u/b", "name": "b", "fork": True}])
    items, err = src.github_candidates("https://github.com/u", http=H())
    assert err == "" and [i["topic"] for i in items] == ["a"]


# ─── API: masking, isolation, public route ──────────────────────────────────

def test_settings_token_masked(client, make_user):
    h, _ = make_user("s1@example.com")
    r = client.put("/api/social/settings", json={"ig_user_id": "1789", "ig_token": TOKEN}, headers=h)
    assert r.status_code == 200
    body = client.get("/api/social/settings", headers=h).json()
    assert TOKEN not in json.dumps(body)
    assert body["settings"]["ig_token_masked"] == "••••LAST" and body["settings"]["ig_token_set"]
    assert client.put("/api/social/settings", json={"public_media_base_url": "http://x"}, headers=h).status_code == 400


def test_api_isolation_and_public_route(client, make_user, monkeypatch):
    monkeypatch.setattr(gen, "generate_draft", lambda cand, kind, llm=None: {
        "caption": "Hook\n\nBody", "hashtags": ["#a", "#b", "#c", "#d", "#e"], "slides": ["Hook", "Two"], "engine": "ai"})
    ha, ua = make_user("a1@example.com")
    hb, _ = make_user("b1@example.com")
    r = client.post("/api/social/generate", json={"source_type": "study", "kind": "carousel", "text": "TIL QLoRA"}, headers=ha)
    assert r.status_code == 200, r.text
    pid = r.json()["post"]["id"]
    assert client.get(f"/api/social/posts/{pid}", headers=ha).status_code == 200
    assert client.get("/api/social/posts", headers=hb).json()["posts"] == []
    assert client.get(f"/api/social/posts/{pid}", headers=hb).status_code == 404
    assert client.get(f"/api/social/posts/{pid}/media/slide_1.png", headers=hb).status_code == 404
    assert client.post(f"/api/social/posts/{pid}/reject", headers=hb).status_code == 404
    assert client.get(f"/api/social/posts/{pid}/media/slide_1.png", headers=ha).headers["content-type"] == "image/png"
    assert client.get("/api/social/posts").status_code == 401

    # Public route: draft media is never served, even with a valid-looking token.
    tok = db.current_user_id.set(ua["id"])
    try:
        conn = db.init_db()
        conn.execute("UPDATE social_posts SET media_token=? WHERE id=?", (f"{ua['id']}-" + "z" * 32, pid))
        conn.commit(); conn.close()
    finally:
        db.current_user_id.reset(tok)
    url = f"/api/social/public/{ua['id']}-{'z' * 32}/slide_1.png"
    assert client.get(url).status_code == 404
    tok = db.current_user_id.set(ua["id"])
    try:
        conn = db.init_db()
        conn.execute("UPDATE social_posts SET status='scheduled', approved_at='2030-01-01T00:00:00Z' WHERE id=?", (pid,))
        conn.commit(); conn.close()
    finally:
        db.current_user_id.reset(tok)
    assert client.get(url).status_code == 200
    assert client.get(f"/api/social/public/{ua['id']}-{'q' * 32}/slide_1.png").status_code == 404
    assert client.get(f"/api/social/public/{ua['id']}-{'z' * 32}/..%2Fdata.db").status_code == 404


def test_test_connection_endpoint(user1):
    assert studio.test_connection()["code"] == "not_configured"
    _configure()
    res = studio.test_connection(http=FakeGraph())
    assert res["status"] == "ok" and res["username"] == "tester"
    assert studio.public_settings()["ig_username"] == "tester"
