"""HTTP front of the chat agent: POST /turn from the web app only (C6; 01-interfaces.md §2)."""

import logging
import os
from hmac import compare_digest
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.agents.chat.agent import Turn, run_turn
from backend.identity.tokens import TokenMaskFilter

SECRET_PATH = Path("/run/secrets/service_auth_web")


def create_app(service_key: bytes) -> FastAPI:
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
        return {"status": "ok", "service": "chat-agent"}

    @app.post("/turn")
    def turn(body: Turn) -> JSONResponse:
        return JSONResponse(jsonable_encoder(run_turn(body)))

    return app


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "info").upper())
    for handler in logging.getLogger().handlers:
        handler.addFilter(TokenMaskFilter())
    uvicorn.run(
        create_app(SECRET_PATH.read_bytes().strip()),
        host="0.0.0.0",  # noqa: S104 (container; internal network only)
        port=int(os.environ.get("PORT", "8000")),
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
