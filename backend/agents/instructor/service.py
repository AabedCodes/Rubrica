"""HTTP front of the instructor agent: POST /turn from the web app only (C7; process 1 -> 4)."""

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.agents.instructor.agent import Turn, run_turn
from backend.common.service import create_service, serve


def create_app(service_key: bytes) -> FastAPI:
    app = create_service("instructor-agent", service_key)

    @app.post("/turn")
    def turn(body: Turn) -> JSONResponse:
        return JSONResponse(jsonable_encoder(run_turn(body)))

    return app


if __name__ == "__main__":
    serve(create_app, "service_auth_web")
