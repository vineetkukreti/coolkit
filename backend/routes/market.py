"""Market Intel routes — per-role demand/skills/coverage from the user's scraped jobs."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from db import init_db

router = APIRouter()


def _bad(message: str, http_status: int = 400, **extra):
    return JSONResponse(status_code=http_status, content={"status": "error", "message": message, **extra})


def _with_conn(fn, *args, **kwargs):
    conn = init_db()
    try:
        return fn(conn, *args, **kwargs)
    finally:
        conn.close()


@router.get("/api/market/roles")
def api_market_roles():
    from services.market_intel import role_options
    return role_options()


@router.get("/api/market/role")
def api_market_role(role: str = ""):
    from services.market_intel import role_report
    res = _with_conn(role_report, role)
    if res["status"] != "ok":
        return _bad(res["message"])
    return res


@router.post("/api/market/improve-resume")
def api_market_improve_resume(req: dict):
    from services.market_intel import improve_resume
    jd = req.get("jd_text") or ""
    if not isinstance(jd, str) or len(jd) > 20000:
        return _bad("Job description too long (max 20,000 characters)")
    res = _with_conn(improve_resume, req.get("role") or "", jd)
    if res["status"] != "ok":
        http = 404 if res.get("code") == "no_snapshot" else 502 if res.get("code", "").startswith("llm") else 400
        return _bad(res["message"], http, code=res.get("code"))
    return res


@router.post("/api/market/learning-plan")
def api_market_learning_plan(req: dict):
    from services.market_intel import learning_plan
    skills = req.get("skills")
    if not isinstance(skills, list):
        return _bad("skills must be a list")
    res = learning_plan(req.get("role") or "", skills)
    if res["status"] != "ok":
        return _bad(res["message"], 502 if "AI" in res["message"] else 400)
    return res


@router.post("/api/market/web-trends")
def api_market_web_trends(req: dict):
    from services.market_intel import web_trends
    res = web_trends(req.get("role") or "")
    if res["status"] != "ok":
        return _bad(res["message"], 502)
    return res
