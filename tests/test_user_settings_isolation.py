"""Per-user settings: profile / SMTP / AI keys isolation + secret masking.

Run: pytest tests/test_user_settings_isolation.py -v
"""

import sqlite3

import pytest

import db
import user_settings as us

SMTP_PW = "a-very-secret-smtp-password-123"
GEMINI = "AIzaSy-gemini-user-a-SECRET-9876"
NVIDIA = "nvapi-user-a-SECRET-key-5555"


@pytest.fixture(autouse=True)
def isolated_settings(tmp_data, monkeypatch):
    # Never touch the real data/.secret_key, and make no test user the legacy
    # owner so nothing falls back to the real config/profile.json or .env.
    monkeypatch.delenv("COOLKIT_SECRET_KEY", raising=False)
    monkeypatch.setattr(us, "SECRET_KEY_PATH", tmp_data / ".secret_key")
    monkeypatch.setattr(us, "_fernet", None)
    monkeypatch.setenv("COOLKIT_LEGACY_USER_ID", "no-legacy-owner")
    yield
    us._fernet = None


def _configure_user_a(client, headers):
    r = client.post("/api/settings/profile", headers=headers,
                    json={"name": "Alice Example", "phone": "+1 555 0100", "location": "Berlin"})
    assert r.status_code == 200, r.text
    r = client.post("/api/settings/smtp", headers=headers, json={
        "smtp_host": "smtp.alice.test", "smtp_port": 2525, "smtp_user": "alice@alice.test",
        "smtp_password": SMTP_PW, "from_email": "alice@alice.test", "from_name": "Alice"})
    assert r.status_code == 200, r.text
    assert client.post("/api/settings/gemini", headers=headers, json={"api_key": GEMINI}).status_code == 200
    assert client.post("/api/settings/nvidia", headers=headers,
                       json={"api_key": NVIDIA, "model": "some/model"}).status_code == 200
    r = client.post("/api/settings/search-config", headers=headers,
                    json={"target_roles": ["Alice Role"], "max_jobs": 7})
    assert r.status_code == 200, r.text


def test_user_a_settings_invisible_to_user_b(make_user, client):
    headers_a, _ = make_user("settings-a@example.com")
    headers_b, _ = make_user("settings-b@example.com")
    _configure_user_a(client, headers_a)

    a = client.get("/api/settings/all", headers=headers_a).json()
    assert a["profile"]["name"] == "Alice Example"
    assert a["profile"]["first_name"] == "Alice"
    assert a["smtp"]["smtp_host"] == "smtp.alice.test"
    assert a["smtp"]["smtp_password_set"] is True
    assert a["gemini"]["api_key_set"] is True
    assert a["nvidia"]["api_key_set"] is True
    assert a["nvidia"]["model"] == "some/model"

    b = client.get("/api/settings/all", headers=headers_b).json()
    assert b["profile"]["name"] == ""
    assert b["profile"]["phone"] == ""
    assert b["smtp"]["smtp_host"] != "smtp.alice.test"
    assert b["smtp"]["smtp_user"] == ""
    assert b["smtp"]["smtp_password_set"] is False
    assert b["gemini"]["api_key_set"] is False
    assert b["nvidia"]["api_key_set"] is False

    assert client.get("/api/profile", headers=headers_b).json()["name"] == ""
    assert client.get("/api/settings/search-config", headers=headers_a).json()["target_roles"] == ["Alice Role"]
    assert "Alice Role" not in client.get("/api/settings/search-config", headers=headers_b).json()["target_roles"]

    status_b = client.get("/api/email/config-status", headers=headers_b).json()
    assert status_b["configured"] is False
    assert status_b["from_email"] == ""


def test_secrets_masked_in_get_responses(make_user, client):
    headers_a, _ = make_user("mask-a@example.com")
    _configure_user_a(client, headers_a)
    for path in ("/api/settings/all", "/api/profile", "/api/email/config-status",
                 "/api/settings/search-config"):
        body = client.get(path, headers=headers_a).text
        for secret in (SMTP_PW, GEMINI, NVIDIA):
            assert secret not in body, f"{path} leaks a secret"
            assert secret[:8] not in body, f"{path} leaks a secret prefix"


def test_accessors_scoped_by_contextvar_and_encrypted_at_rest(make_user, client):
    _, user_a = make_user("acc-a@example.com")
    _, user_b = make_user("acc-b@example.com")

    tok = db.current_user_id.set(user_a["id"])
    try:
        us.save_smtp_config("h", 587, "u", SMTP_PW, "f@x.test", "F")
        us.save_ai_key("gemini", GEMINI)
        assert us.get_smtp_config()["password"] == SMTP_PW
        assert us.get_ai_key("gemini") == GEMINI
        from llm.client import _key
        assert _key("gemini") == GEMINI
    finally:
        db.current_user_id.reset(tok)

    tok = db.current_user_id.set(user_b["id"])
    try:
        assert us.get_smtp_config()["password"] == ""
        assert us.get_ai_key("gemini") == ""
        from llm.client import _key
        assert _key("gemini") == ""
    finally:
        db.current_user_id.reset(tok)

    # Raw DB file must not contain plaintext secrets.
    raw = sqlite3.connect(str(db._user_db_path(user_a["id"])))
    dump = "\n".join(r[0] for r in raw.execute("SELECT value_json FROM user_settings"))
    raw.close()
    assert SMTP_PW not in dump and GEMINI not in dump


def test_worker_thread_carries_user_settings(make_user, client):
    import threading
    from worker_ctx import run_with_user
    _, user_a = make_user("thr-a@example.com")
    tok = db.current_user_id.set(user_a["id"])
    try:
        us.save_profile({"name": "Thread Alice"})
    finally:
        db.current_user_id.reset(tok)

    seen = {}
    t = threading.Thread(target=run_with_user(user_a["id"], lambda: seen.update(p=us.get_profile())))
    t.start(); t.join()
    assert seen["p"]["name"] == "Thread Alice"


def test_secret_key_file_created_0600(tmp_data):
    us.encrypt("x")
    path = tmp_data / ".secret_key"
    assert path.exists()
    assert (path.stat().st_mode & 0o777) == 0o600


def test_legacy_owner_falls_back_to_global_config(monkeypatch, tmp_data):
    import config
    monkeypatch.setenv("COOLKIT_LEGACY_USER_ID", "42")
    monkeypatch.setenv("GEMINI_API_KEY", "env-gemini-key-for-owner")
    tok = db.current_user_id.set(42)
    try:
        assert us.get_profile().get("name") == config.PROFILE.get("name")
        assert us.get_ai_key("gemini") == "env-gemini-key-for-owner"
    finally:
        db.current_user_id.reset(tok)
    tok = db.current_user_id.set(43)
    try:
        assert us.get_ai_key("gemini") == ""
    finally:
        db.current_user_id.reset(tok)
