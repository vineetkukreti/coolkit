"""Autopilot settings: owner-only, validated, safe defaults."""
import pytest

import user_settings as us


@pytest.fixture
def owner_and_guest(make_user, monkeypatch, tmp_data):
    monkeypatch.delenv("COOLKIT_SECRET_KEY", raising=False)
    monkeypatch.setattr(us, "SECRET_KEY_PATH", tmp_data / ".secret_key")
    monkeypatch.setattr(us, "_fernet", None)
    ho, owner = make_user("owner@example.com")
    hg, guest = make_user("guest@example.com")
    monkeypatch.setenv("COOLKIT_LEGACY_USER_ID", str(owner["id"]))
    us._invalidate_career_cache()
    return ho, hg


def test_defaults_are_safe(client, owner_and_guest):
    ho, _ = owner_and_guest
    cfg = client.get("/api/autopilot", headers=ho).json()["config"]
    assert cfg["enabled"] is False
    assert cfg["channels"] == ["naukri"]          # no cold emails / LinkedIn by default
    assert cfg["max_applications"] <= 20


def test_owner_can_save_and_bad_values_rejected(client, owner_and_guest):
    ho, _ = owner_and_guest
    r = client.put("/api/autopilot", headers=ho, json={"enabled": True, "run_at": "08:15", "max_applications": 10})
    assert r.status_code == 200 and r.json()["config"]["run_at"] == "08:15"
    assert client.put("/api/autopilot", headers=ho, json={"max_applications": 500}).status_code == 400
    assert client.put("/api/autopilot", headers=ho, json={"run_at": "25:99"}).status_code == 400
    assert client.put("/api/autopilot", headers=ho, json={"channels": ["spam"]}).status_code == 400


def test_guest_cannot_control_autopilot(client, owner_and_guest):
    _, hg = owner_and_guest
    assert client.put("/api/autopilot", headers=hg, json={"enabled": True}).status_code == 403
    assert client.post("/api/autopilot/run-now", headers=hg).status_code == 403
