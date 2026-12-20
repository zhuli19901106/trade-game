from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import router
from .config import APP_NAME, APP_VERSION, Settings
from .errors import ServiceError
from .services import AppServices


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings.from_env()
    app = FastAPI(
        title=f"{APP_NAME} API",
        version=APP_VERSION,
        docs_url="/api/swagger",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = resolved
    app.state.services = AppServices(resolved)

    # Local-only service; the Electron renderer loads from file:// in production
    # (Origin: null), so allow any origin on loopback. Never expose this server
    # on a public interface.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ServiceError)
    async def handle_service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.get("/")
    def root() -> dict:
        return {
            "name": f"{APP_NAME} API",
            "version": APP_VERSION,
            "read_only": True,
            "health": "/api/health",
            "swagger": "/api/swagger",
        }

    app.include_router(router)
    return app


app = create_app()
