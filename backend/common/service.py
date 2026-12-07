"""HTTP front for services only the web app may call (01-interfaces.md §2; C6, C7).

Every request except /healthz needs the service's shared secret in X-Service-Auth.
Errors are fixed codes; request content is never echoed (C33).
"""

import logging
import os
from hmac import compare_digest
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.identity.tokens import TokenMaskFilter

SECRETS = Path("/run/secrets")


def create_service(name: str, service_key: bytes) -> FastAPI:
    if not service_key:
        raise ValueError("empty service key")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def only_web(request: Request, call_next):
        sent = request.headers.get("X-Service-Auth", "").encode()
        if request.url.path != "/healthz" and not compare_digest(sent, service_key):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": "invalid_request"}, status_code=400)  # never the body

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": name}

    return app


def serve(create_app, secret: str) -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "info").upper())
    for handler in logging.getLogger().handlers:
        handler.addFilter(TokenMaskFilter())
    uvicorn.run(
        create_app((SECRETS / secret).read_bytes().strip()),
        host="0.0.0.0",  # noqa: S104 (container; internal network only)
        port=int(os.environ.get("PORT", "8000")),
        log_config=None,
        access_log=False,
    )
