from __future__ import annotations

import os
import time

from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import handle_mcp_request, router
from .config import APP_NAME, APP_VERSION, Settings
from .errors import ServiceError
from .services import AppServices


def _startup_reference() -> tuple[float, float, str]:
    """Return (monotonic origin, epoch origin, basis).

    When Electron spawns the backend it sets TRADEGAME_PROCESS_STARTED_AT
    (epoch seconds), so boot_seconds covers interpreter start -> services ready.
    Standalone uvicorn falls back to module import time.
    """
    raw = os.environ.get("TRADEGAME_PROCESS_STARTED_AT")
    if raw:
        try:
            epoch = float(raw)
            elapsed = time.time() - epoch
            if 0 <= elapsed <= 600:
                return time.monotonic() - elapsed, epoch, "electron_spawn"
        except (TypeError, ValueError):
            pass
    return time.monotonic(), time.time(), "module_import"


PROCESS_STARTED_MONOTONIC, PROCESS_STARTED_EPOCH, PROCESS_START_BASIS = _startup_reference()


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
    services = AppServices(resolved)
    app.state.services = services
    services.performance.set_boot_seconds(
        time.monotonic() - PROCESS_STARTED_MONOTONIC,
        basis=PROCESS_START_BASIS,
        process_started_at=PROCESS_STARTED_EPOCH,
    )

    # Local-only service; the Electron renderer loads from file:// in production
    # (Origin: null), so allow any origin on loopback. Never expose this server
    # on a public interface.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def record_api_performance(request: Request, call_next):
        # Only timing metadata is recorded (route template + status + duration);
        # never query params, bodies or user content.
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            if request.url.path.startswith("/api/"):
                current = getattr(request.app.state, "services", None)
                metrics = getattr(current, "performance", None)
                if metrics is not None:
                    route_obj = request.scope.get("route")
                    route_path = getattr(route_obj, "path", None)
                    route = str(route_path) if isinstance(route_path, str) and route_path else request.url.path[:160]
                    try:
                        metrics.record(
                            request.method,
                            route,
                            status_code,
                            (time.perf_counter() - started) * 1000.0,
                        )
                    except Exception:  # noqa: BLE001 - metrics must never break requests
                        pass

    @app.exception_handler(ServiceError)
    async def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        services = getattr(request.app.state, "services", None)
        events = getattr(services, "events", None)
        if events is not None:
            try:
                events.record(
                    "warning" if exc.status_code >= 500 else "info",
                    "api",
                    f"{request.method} {request.url.path} -> {exc.status_code}: {exc.message}",
                )
            except Exception:  # noqa: BLE001
                pass
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        services = getattr(request.app.state, "services", None)
        events = getattr(services, "events", None)
        if events is not None:
            try:
                events.record(
                    "error",
                    "api",
                    f"{request.method} {request.url.path} 未处理异常: {type(exc).__name__}: {str(exc)[:160]}",
                )
            except Exception:  # noqa: BLE001
                pass
        return JSONResponse(
            status_code=500,
            content={"detail": "后端内部错误，已记录到本机诊断日志；请重试或导出诊断包排查。"},
        )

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

    @app.post("/mcp")
    async def mcp_root(request: Request, payload: Any = Body(...)) -> Any:
        return await handle_mcp_request(request, payload)

    return app


app = create_app()
