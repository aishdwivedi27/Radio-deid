"""The local OHIF DICOM viewer server (owner, D-071). TR-REV-05.

A second, small web server on ``127.0.0.1:<viewer_port>``, started and stopped with the app by the
composition root (``app/server.py``). It serves the vendored OHIF build from ``vendor/ohif`` with the
station's own ``app-config.js`` (no other data source, no service worker), and, for a valid viewer token
only, one pending record's study description and de-identified DICOM files. OHIF loads both from its own
origin, so no cookie or cross-origin request is involved. Nothing here is reachable from another computer.
"""

from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app.auth.errors import AppError
from app.config import LOOPBACK, OHIF_DIR
from app.services.context import ServiceContext
from app.services.records import original, viewer

log = logging.getLogger(__name__)
CONFIG_JS = Path(__file__).with_name("ohif_app_config.js")
LINK_ID = r"^[A-Za-z0-9_-]{20,64}$"  # the viewer token (secrets.token_urlsafe)
IMAGE = r"^S[0-9A-F]{12}-\d{4}-\d{6}(-[a-z])?$"
_HEADERS = {
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
_LOCAL_REFUSED = (
    "<!doctype html><title>Not available</title><p>Open the original from the review screen "
    "(Reviewer or Custodian). This link has expired or is not valid.</p>"
)
_TYPES = {".js": "application/javascript", ".mjs": "application/javascript", ".wasm": "application/wasm"}


def create_viewer_app(ctx: ServiceContext, ohif_dir: Path = OHIF_DIR) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    root = ohif_dir.resolve()

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers.update(_HEADERS)
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"error": exc.code, "message": exc.message}, status_code=exc.status)

    @app.get("/data/{token}/study.json")
    def study(token: str = PathParam(pattern=LINK_ID)) -> Response:
        return JSONResponse(viewer.manifest(ctx, token), headers={"Cache-Control": "no-store"})

    @app.get("/data/{token}/{image_id}.dcm")
    def dicom(token: str = PathParam(pattern=LINK_ID), image_id: str = PathParam(pattern=IMAGE)) -> Response:
        path = viewer.dicom_path(ctx, token, image_id)
        return FileResponse(path, media_type="application/dicom", headers={"Cache-Control": "no-store"})

    @app.get("/app-config.js")
    def config() -> Response:
        no_store = {"Cache-Control": "no-store"}
        return FileResponse(CONFIG_JS, media_type="application/javascript", headers=no_store)

    @app.get("/local")  # OHIF hands /local over to its study list, which the station turns off
    @app.get("/localbasic")  # local files straight into the viewer: the link the review screen gives
    def local(t: str | None = None) -> Response:
        """OHIF local-file mode (compare with the original, D-072): only with a live link from the review
        screen; the browser reads the files the reviewer picks, nothing is sent to this server."""
        if not original.allowed(t):
            return HTMLResponse(_LOCAL_REFUSED, status_code=403)
        no_store = {"Cache-Control": "no-store"}
        return FileResponse(root / "index.html", media_type="text/html", headers=no_store)

    @app.get("/{rest:path}")
    def static(rest: str) -> Response:
        target = (root / rest).resolve()
        if rest and target.is_file() and target.is_relative_to(root):
            return FileResponse(target, media_type=_TYPES.get(target.suffix))
        return FileResponse(root / "index.html", media_type="text/html")  # OHIF routes such as /viewer

    return app


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((LOOPBACK, port)) != 0


def start_viewer(ctx: ServiceContext, port: int, ohif_dir: Path = OHIF_DIR) -> Callable[[], None]:
    """Run the viewer server in a background thread; returns its stop function. Missing files or a busy
    port leave the review screen working: opening the viewer then answers 409 or fails to connect."""
    if not viewer.viewer_installed(ohif_dir):
        log.info("viewer not installed: OHIF files missing")
        return lambda: None
    if not _port_free(port):
        log.warning("viewer port %s is busy: the DICOM viewer is not started", port)
        return lambda: None
    config = uvicorn.Config(create_viewer_app(ctx, ohif_dir), host=LOOPBACK, port=port, log_level="warning",
                            access_log=False, lifespan="off")  # fmt: skip
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="ohif-viewer", daemon=True)
    thread.start()
    log.info("viewer started on port %s", port)

    def stop() -> None:
        server.should_exit = True
        thread.join(timeout=5)

    return stop
