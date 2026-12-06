"""Instagram Graph API client for Social Studio (official API only, no browser).

Flow (https://developers.facebook.com/docs/instagram-platform/content-publishing):
  image     POST /{ig}/media {image_url, caption}
  carousel  POST /{ig}/media {image_url, is_carousel_item} per child, then
            POST /{ig}/media {media_type=CAROUSEL, children, caption}
  reel      POST /{ig}/media {media_type=REELS, video_url, caption, cover_url}
  poll      GET  /{container}?fields=status_code   until FINISHED (ERROR/EXPIRED = fail)
  publish   POST /{ig}/media_publish {creation_id}
  permalink GET  /{media_id}?fields=permalink

The access token is sent in the request body/params and is scrubbed from every
error message this module returns.
"""

from __future__ import annotations

import time

import requests

GRAPH_VERSION = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
POLL_INTERVAL_S = 5
POLL_TIMEOUT_S = 300


class PublishError(Exception):
    pass


def _scrub(msg: str, token: str) -> str:
    msg = str(msg or "")
    return msg.replace(token, "••••") if token else msg


def _call(http, method: str, path: str, token: str, data: dict | None = None) -> dict:
    url = f"{GRAPH_BASE}/{path.lstrip('/')}"
    payload = dict(data or {})
    payload["access_token"] = token
    try:
        if method == "GET":
            r = http.get(url, params=payload, timeout=30)
        else:
            r = http.post(url, data=payload, timeout=60)
    except requests.RequestException as e:
        raise PublishError(_scrub(f"Instagram API unreachable: {e.__class__.__name__}", token))
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or (isinstance(body, dict) and "error" in body):
        err = (body or {}).get("error") or {}
        msg = err.get("error_user_msg") or err.get("message") or f"HTTP {r.status_code}"
        code = err.get("code")
        hint = ""
        if code == 190:
            hint = " The access token is invalid or expired; generate a new long-lived token."
        elif code in (10, 200):
            hint = " The Meta app is missing a permission (instagram_content_publish / instagram_basic)."
        elif code == 9004 or ("media" in msg.lower() and "url" in msg.lower()):
            hint = " Instagram could not download the media; check that the public media URL is reachable over HTTPS."
        raise PublishError(_scrub(f"Instagram API error: {msg}{hint}", token))
    return body if isinstance(body, dict) else {}


def test_connection(ig_user_id: str, token: str, http=requests) -> dict:
    body = _call(http, "GET", f"{ig_user_id}", token, {"fields": "username"})
    return {"username": body.get("username", ""), "id": body.get("id", ig_user_id)}


def wait_until_finished(http, container_id: str, token: str, sleep=time.sleep,
                        interval: float = POLL_INTERVAL_S, timeout: float = POLL_TIMEOUT_S) -> None:
    waited = 0.0
    while True:
        body = _call(http, "GET", container_id, token, {"fields": "status_code,status"})
        code = body.get("status_code")
        if code in ("FINISHED", "PUBLISHED"):
            return
        if code in ("ERROR", "EXPIRED"):
            raise PublishError(f"Instagram could not process the media ({code}: {body.get('status', '')}).")
        if waited >= timeout:
            raise PublishError("Instagram is still processing the media after 5 minutes; try again later.")
        sleep(interval)
        waited += interval


def publish_media(ig_user_id: str, token: str, kind: str, media_urls: list[str], caption: str,
                  http=requests, sleep=time.sleep, cover_url: str = "") -> dict:
    """Create the container(s), wait, publish. Returns {ig_media_id, permalink}."""
    if not media_urls:
        raise PublishError("Post has no rendered media.")
    if not all(u.startswith("https://") for u in media_urls):
        raise PublishError("Instagram requires public HTTPS media URLs.")
    me = str(ig_user_id)

    if kind == "image":
        cid = _call(http, "POST", f"{me}/media", token, {"image_url": media_urls[0], "caption": caption})["id"]
        wait_until_finished(http, cid, token, sleep=sleep, interval=2, timeout=60)
    elif kind == "carousel":
        if not 2 <= len(media_urls) <= 10:
            raise PublishError("A carousel needs 2 to 10 slides.")
        children = []
        for u in media_urls:
            children.append(_call(http, "POST", f"{me}/media", token,
                                  {"image_url": u, "is_carousel_item": "true"})["id"])
        for child in children:
            wait_until_finished(http, child, token, sleep=sleep, interval=2, timeout=60)
        cid = _call(http, "POST", f"{me}/media", token,
                    {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption})["id"]
        wait_until_finished(http, cid, token, sleep=sleep, interval=2, timeout=60)
    elif kind == "reel":
        data = {"media_type": "REELS", "video_url": media_urls[0], "caption": caption, "share_to_feed": "true"}
        if cover_url:
            data["cover_url"] = cover_url
        cid = _call(http, "POST", f"{me}/media", token, data)["id"]
        wait_until_finished(http, cid, token, sleep=sleep)
    else:
        raise PublishError(f"Unknown post kind '{kind}'.")

    media_id = _call(http, "POST", f"{me}/media_publish", token, {"creation_id": cid})["id"]
    permalink = ""
    try:
        permalink = _call(http, "GET", media_id, token, {"fields": "permalink"}).get("permalink", "")
    except PublishError:
        pass   # published fine; permalink is cosmetic
    return {"ig_media_id": media_id, "permalink": permalink}
