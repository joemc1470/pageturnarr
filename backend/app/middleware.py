"""Single enforcement point for API-key auth on /api/* routes.

Sonarr/Radarr convention: X-Api-Key header or ?apikey= query param.
Everything outside /api (the SPA + static assets) is untouched so the
UI can always load and prompt the user for a key.
"""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import settings
from app.services.auth import get_cached_api_key

# Health/ping stays open — monitoring tools and download-client status
# checks shouldn't need a key.
EXEMPT_PATHS = {"/api/system/health"}


class ApiKeyAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if settings.pageturnarr_auth_disabled:
            return await call_next(request)

        # Let CORS preflight through regardless of middleware ordering —
        # browsers never attach custom headers to an OPTIONS preflight.
        if request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        if not path.startswith("/api") or path in EXEMPT_PATHS:
            return await call_next(request)

        api_key = get_cached_api_key()
        provided = request.headers.get("X-Api-Key") or request.query_params.get("apikey")
        if not api_key or provided != api_key:
            return JSONResponse(
                {"detail": "Unauthorized — missing or invalid API key"},
                status_code=401,
            )

        return await call_next(request)
