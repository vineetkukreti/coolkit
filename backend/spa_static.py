"""StaticFiles with single-page-app fallback.

Client-side routes (/register, /pipeline, /lead/42 ...) don't exist on disk, so
plain StaticFiles(html=True) 404s on a refresh or deep link. For GET/HEAD
requests outside /api whose last path segment has no file extension, serve
index.html instead and let React Router handle it. Missing assets
(/assets/x.js) and unknown /api paths still 404.
"""

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


def _is_spa_route(path: str) -> bool:
    if path == "/api" or path.startswith("/api/"):
        return False
    last = path.rstrip("/").rsplit("/", 1)[-1]
    return "." not in last


class SPAStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or not self._fallback_ok(scope):
                raise
            return await super().get_response("index.html", scope)
        if response.status_code == 404 and self._fallback_ok(scope):
            return await super().get_response("index.html", scope)
        return response

    @staticmethod
    def _fallback_ok(scope) -> bool:
        return scope.get("method") in ("GET", "HEAD") and _is_spa_route(scope.get("path", ""))
