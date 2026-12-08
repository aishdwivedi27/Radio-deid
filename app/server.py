"""Composition root for the running app: the web app plus the job worker (SPEC §15.4 ``serve``).

Like ``app.config`` and ``app.__main__`` this module sits outside the layers: it joins ``app.api`` and
``app.worker``, which must never import each other. It also starts the local OHIF viewer server (D-071).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI

from app.api.main import WEB_DIST, create_app
from app.api.viewer_app import start_viewer
from app.config import Settings
from app.services.context import ServiceContext
from app.worker.runner import start_worker

Stop = Callable[[], None]


def _background(settings: Settings, worker: bool, viewer: bool) -> Callable[[ServiceContext], Stop]:
    def start(ctx: ServiceContext) -> Stop:
        stops = [start_worker(ctx)] if worker else []
        if viewer:
            stops.append(start_viewer(ctx, settings.viewer_port))

        def stop() -> None:
            for fn in reversed(stops):
                fn()

        return stop

    return start


def build_app(
    settings: Settings, web_dist: Path | None = WEB_DIST, worker: bool = True, viewer: bool = True
) -> FastAPI:
    """``viewer``: start the local OHIF viewer server with the app (off in tests that do not need it)."""
    background = _background(settings, worker, viewer) if worker or viewer else None
    return create_app(web_dist=web_dist, settings=settings, background=background)
