from fastapi import FastAPI
from fastapi.responses import JSONResponse


def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})


def ping() -> JSONResponse:
    return JSONResponse({"pong": True})


def create_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_api_route("/health", health, methods=["GET"])
    app.add_api_route("/ping", ping, methods=["GET"])
    return app
