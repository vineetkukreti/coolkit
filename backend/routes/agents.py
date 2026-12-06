"""Agent Hub routes — connectors, agent catalog, runs and approvals."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter()


def _bad(message: str, http_status: int = 400, **extra):
    return JSONResponse(status_code=http_status, content={"status": "error", "message": message, **extra})


@router.get("/api/agents/connectors")
def api_get_connectors():
    from services.agent_connectors import detect_clis, public_connectors
    return {"status": "ok", "connectors": public_connectors(), "clis": detect_clis()}


@router.put("/api/agents/connectors")
def api_save_connectors(req: dict):
    from services.agent_connectors import save_connectors
    res = save_connectors(req)
    if res["status"] != "ok":
        return _bad(res["message"], errors=res.get("errors", []))
    return res


@router.post("/api/agents/connectors/test-browser")
def api_test_browser(req: dict | None = None):
    from services.agent_connectors import test_browser_connection
    req = req or {}
    key = req.get("obscura_api_key")
    if isinstance(key, str) and (not key.strip() or key.startswith("••••")):
        key = None  # use the stored key
    res = test_browser_connection(req.get("provider"), req.get("obscura_cdp_url") or None, key)
    if res["status"] != "ok":
        return _bad(res["message"], 502, provider=res.get("provider"))
    return res


@router.get("/api/agents/catalog")
def api_catalog():
    from services.agent_hub import public_catalog
    return {"status": "ok", "agents": public_catalog()}


@router.post("/api/agents/runs")
def api_create_run(req: dict):
    from services.agent_hub import create_run
    res = create_run(str(req.get("agent") or ""), req.get("inputs") or {}, req.get("runner") or None)
    if res["status"] != "ok":
        return _bad(res["message"])
    return res


@router.get("/api/agents/runs")
def api_list_runs(status: str = "", limit: int = 100):
    from services.agent_hub import STATUSES, list_runs
    if status and status not in STATUSES:
        return _bad("Unknown status filter")
    return {"status": "ok", "runs": list_runs(status or None, max(1, min(limit, 500)))}


@router.get("/api/agents/runs/{run_id}")
def api_get_run(run_id: int):
    from services.agent_hub import get_run
    run = get_run(run_id)
    if not run:
        return _bad("Run not found", 404)
    return {"status": "ok", "run": run}


@router.post("/api/agents/runs/{run_id}/review")
def api_review_run(run_id: int, req: dict):
    from services.agent_hub import review_run
    res = review_run(run_id, str(req.get("decision") or ""), req.get("edited_output"))
    if res["status"] != "ok":
        return _bad(res["message"], res.get("code", 400))
    return res


@router.get("/api/agents/squads")
def api_squads():
    from services.agent_hub import public_squads
    return {"status": "ok", "squads": public_squads()}


@router.post("/api/agents/squads/{squad}")
def api_spawn_squad(squad: str, req: dict | None = None):
    from services.agent_hub import spawn_squad
    req = req or {}
    res = spawn_squad(squad, req.get("inputs") or {}, runner=req.get("runner"))
    if res["status"] != "ok":
        return _bad(res["message"])
    return res
