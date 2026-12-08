"""Process 1, the web app: /api and the built React app (E4; 01-interfaces.md §2, §10).

Run with `python -m backend.app.main`. One process only: the sign-in limits, used TOTP
codes and recent chat turns live in its memory. Add a router to ROUTERS to add
routes; it is served under /api.
"""

import logging
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

from backend.app.errors import ApiError, error_response
from backend.app.routes import (
    assignments,
    auth,
    chat,
    content,
    controls,
    courses,
    grading,
    instructor,
    oversight,
)
from backend.app.security import security_middleware
from backend.identity.tokens import TokenMaskFilter

FRONTEND = Path("/app/frontend_dist")
ROUTERS = (
    auth.router,
    courses.router,
    controls.router,
    chat.router,
    instructor.router,
    grading.router,
    assignments.router,
    content.router,
    oversight.router,
)


class ReactApp(StaticFiles):
    """Built files, and index.html for the React router's own paths."""

    async def get_response(self, path: str, scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or Path(path).suffix:
                raise
            return await super().get_response("index.html", scope)


def create_app(frontend: Path = FRONTEND) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(security_middleware)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> Response:
        return error_response(error.code)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _error: RequestValidationError) -> Response:
        return error_response("invalid_request")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> Response:
        # Unknown paths and methods both answer 404; §10.1 has no code for 405.
        return error_response("not_found" if error.status_code in (404, 405) else "invalid_request")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": "web"}

    for router in ROUTERS:
        app.include_router(router, prefix="/api")

    @app.get("/api/{path:path}")
    def unknown_api_path(path: str) -> None:
        raise ApiError("not_found")  # never the React app

    if (frontend / "index.html").is_file():
        app.mount("/", ReactApp(directory=frontend, html=True))
    return app


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "info").upper())
    for handler in logging.getLogger().handlers:
        handler.addFilter(TokenMaskFilter())
    uvicorn.run(
        create_app(),
        host="0.0.0.0",  # noqa: S104 (container; reached only through edge)
        port=int(os.environ.get("PORT", "8000")),
        log_config=None,
        access_log=False,  # edge logs requests
        proxy_headers=False,  # security.client_ip reads the edge's header itself
        server_header=False,
    )


if __name__ == "__main__":
    main()
