"""Orchestrator routes — daily cycle management."""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class OrchestratorRequest(BaseModel):
    max_applications: int = 500
    run_scrapers: bool = True


@router.post("/api/orchestrator/start")
def api_start_orchestrator(req: OrchestratorRequest):
    from services.orchestrator import start_daily_cycle
    result = start_daily_cycle(
        max_applications=req.max_applications,
        run_scrapers=req.run_scrapers,
    )
    if isinstance(result, dict) and result.get("status") not in ("error",):
        import run_owner; run_owner.claim("daily cycle")
    return result


@router.post("/api/orchestrator/stop")
def api_stop_orchestrator():
    import run_owner
    if not run_owner.is_mine("daily cycle"):
        return run_owner.forbidden("daily cycle")
    from services.orchestrator import stop_daily_cycle
    return stop_daily_cycle()


@router.get("/api/orchestrator/status")
def api_orchestrator_status():
    import run_owner
    if not run_owner.is_mine("daily cycle"):
        return run_owner.idle_status("daily cycle")
    from services.orchestrator import get_orchestrator_status
    return get_orchestrator_status()
