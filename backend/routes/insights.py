"""Insights › Overview (per-user funnel, channel reply rates, recommendations)."""

from fastapi import APIRouter

from db import init_db

router = APIRouter()


@router.get("/api/insights/overview")
def api_insights_overview():
    from services.insights_overview import get_overview
    conn = init_db()
    try:
        return get_overview(conn)
    finally:
        conn.close()
