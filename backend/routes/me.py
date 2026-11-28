"""Current-user capability flags and getting-started journey progress."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/api/me/capabilities")
def api_capabilities():
    from services.journey import get_capabilities
    return get_capabilities()


@router.get("/api/journey")
def api_journey():
    from services.journey import get_journey
    return get_journey()
