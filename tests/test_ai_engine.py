"""AI engine setting: a coding-agent CLI replaces the AI APIs for text generation."""
import pytest

import db
from llm import client
from services import agent_connectors as ac


@pytest.fixture
def as_user(tmp_data, monkeypatch):
    tok = db.current_user_id.set(42)
    monkeypatch.setattr(ac, "cli_runners_allowed", lambda: True)
    yield 42
    db.current_user_id.reset(tok)


def test_default_engine_is_api(as_user):
    assert ac.get_connectors()["ai_engine"] == "api"
    assert ac.active_ai_engine() == ""


def test_save_rejects_unknown_engine(as_user):
    res = ac.save_connectors({"ai_engine": "gpt-shell"})
    assert res["status"] == "error"
    assert ac.get_connectors()["ai_engine"] == "api"


def test_chosen_cli_writes_text_and_no_api_is_called(as_user, monkeypatch):
    assert ac.save_connectors({"ai_engine": "codex"})["status"] == "ok"
    assert ac.public_connectors()["ai_engine"] == "codex"
    seen = {}

    def fake_run_cli(runner, prompt, timeout=0, **kw):
        seen["runner"], seen["prompt"] = runner, prompt + " " + kw.get("system", "")
        return {"status": "ok", "output": "Subject: Hi\n\nBody"}

    monkeypatch.setattr(ac, "run_cli", fake_run_cli)
    monkeypatch.setattr(client, "call_nvidia", lambda *a, **k: pytest.fail("API must not be called"))
    monkeypatch.setattr(client.requests, "post", lambda *a, **k: pytest.fail("API must not be called"))

    out = client.call_cloud_llm("Write the email", system_prompt="You are a recruiter-savvy writer")
    assert out == "Subject: Hi\n\nBody"
    assert seen["runner"] == "codex"
    assert "Write the email" in seen["prompt"] and "recruiter-savvy" in seen["prompt"]


def test_cli_failure_does_not_fall_back_to_apis(as_user, monkeypatch):
    ac.save_connectors({"ai_engine": "claude"})
    monkeypatch.setattr(ac, "run_cli", lambda *a, **k: {"status": "error", "message": "claude timed out"})
    monkeypatch.setattr(client.requests, "post", lambda *a, **k: pytest.fail("API must not be called"))
    with pytest.raises(RuntimeError, match="timed out"):
        client.call_cloud_llm("x")
    llm = client.LLMClient()
    monkeypatch.setattr(llm, "call_ollama", lambda *a, **k: "")
    assert llm.call("x") == ""


def test_engine_ignored_when_cli_runners_not_allowed(as_user, monkeypatch):
    ac.save_connectors({"ai_engine": "agy"})
    monkeypatch.setattr(ac, "cli_runners_allowed", lambda: False)
    assert ac.active_ai_engine() == ""


def test_agy_default_uses_print_mode():
    w = lambda n: f"/usr/bin/{n}"
    assert ac.build_runner_command("agy", "hi", which=w) == ["/usr/bin/agy", "-p", "hi"]
