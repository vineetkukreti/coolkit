from db import current_user_id
import run_owner


def test_only_starter_can_control_run():
    tok = current_user_id.set(1)
    try:
        run_owner.claim("scraper")
        assert run_owner.is_mine("scraper")
    finally:
        current_user_id.reset(tok)
    tok = current_user_id.set(2)
    try:
        assert not run_owner.is_mine("scraper")
        assert run_owner.forbidden("scraper").status_code == 403
        assert run_owner.idle_status("scraper")["running"] is False
    finally:
        current_user_id.reset(tok)


def test_unclaimed_run_is_open():
    assert run_owner.is_mine("never-started")
