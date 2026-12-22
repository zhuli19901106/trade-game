"""Frozen backend entrypoint for the packaged Windows desktop app.

Electron starts this executable with TRADEGAME_BACKEND_PORT set and
TRADEGAME_DATA_DIR pointing at the user's AppData directory. In development the
same application is started with `python -m uvicorn tradegame_backend.main:app`.
"""

from __future__ import annotations

import multiprocessing
import os
import sys

import uvicorn

from tradegame_backend.main import app


def _resolve_port() -> int:
    raw = os.environ.get("TRADEGAME_BACKEND_PORT")
    if not raw and len(sys.argv) > 1:
        raw = sys.argv[1]
    if not raw:
        return 8765
    try:
        port = int(raw)
    except (TypeError, ValueError):
        return 8765
    return port if 1 <= port <= 65535 else 8765


def main() -> None:
    host = os.environ.get("TRADEGAME_BACKEND_HOST", "127.0.0.1")
    port = _resolve_port()
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=True,
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
