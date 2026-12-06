"""Social Studio routes (/api/social). Thin: validate -> service -> JSON.

Publishing only happens via /approve (publish now) or /schedule — both explicit
user actions. /api/social/public/* is the only unauthenticated path: it serves
media for approved/scheduled posts by an unguessable per-post token so the
Instagram Graph API can download it.
"""

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

router = APIRouter()

_MEDIA_TYPES = {".png": "image/png", ".mp4": "video/mp4"}


def _resp(res: dict, ok_status: int = 200):
    if res.get("status") == "ok":
        return res
    code = 404 if res.get("code") == "not_found" else 400
    return JSONResponse(status_code=code, content=res)


def _svc():
    from services import social_studio
    return social_studio


@router.get("/api/social/posts")
def api_list(status: str = ""):
    svc = _svc()
    if status and status not in svc.STATUSES:
        return _resp({"status": "error", "message": "Unknown status filter"})
    return {"status": "ok", "posts": svc.list_posts(status)}


@router.get("/api/social/posts/{post_id}")
def api_get(post_id: int):
    post = _svc().get_post(post_id)
    if not post:
        return _resp({"status": "error", "code": "not_found", "message": "Post not found"})
    return {"status": "ok", "post": post}


@router.post("/api/social/generate")
def api_generate(req: dict):
    return _resp(_svc().generate(
        source_type=str(req.get("source_type") or ""), kind=str(req.get("kind") or "image"),
        text=str(req.get("text") or ""), source_ref=str(req.get("source_ref") or "")))


@router.put("/api/social/posts/{post_id}")
def api_edit(post_id: int, req: dict):
    allowed = {k: req[k] for k in ("caption", "hashtags", "slides") if k in req}
    return _resp(_svc().edit_post(post_id, allowed))


@router.post("/api/social/posts/{post_id}/approve")
def api_approve(post_id: int):
    return _resp(_svc().approve_post(post_id))


@router.post("/api/social/posts/{post_id}/schedule")
def api_schedule(post_id: int, req: dict):
    return _resp(_svc().schedule_post(post_id, str(req.get("scheduled_at") or "")))


@router.post("/api/social/posts/{post_id}/reject")
def api_reject(post_id: int):
    return _resp(_svc().reject_post(post_id))


@router.delete("/api/social/posts/{post_id}")
def api_delete(post_id: int):
    return _resp(_svc().delete_post(post_id))


@router.get("/api/social/posts/{post_id}/media/{name}")
def api_media(post_id: int, name: str):
    path = _svc().media_file_for(post_id, name)
    if not path:
        return _resp({"status": "error", "code": "not_found", "message": "Media not found"})
    return FileResponse(path, media_type=_MEDIA_TYPES.get(path.suffix, "application/octet-stream"))


@router.get("/api/social/public/{token}/{name}")
def api_public_media(token: str, name: str):
    path = _svc().public_media_file(token, name)
    if not path:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Not found"})
    return FileResponse(path, media_type=_MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
                        headers={"Cache-Control": "no-store"})


@router.get("/api/social/settings")
def api_get_settings():
    svc = _svc()
    return {"status": "ok", "settings": svc.public_settings(), "scheduler": svc.get_scheduler_status(),
            "publish_ready": svc.publish_readiness() == "", "publish_blocker": svc.publish_readiness()}


@router.put("/api/social/settings")
def api_save_settings(req: dict):
    return _resp(_svc().save_settings(req))


@router.post("/api/social/test-connection")
def api_test_connection():
    return _resp(_svc().test_connection())


@router.get("/api/social/sources")
def api_sources():
    return _resp(_svc().sources_preview())
