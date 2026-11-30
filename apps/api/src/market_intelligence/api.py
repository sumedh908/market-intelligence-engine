from __future__ import annotations

import logging
from http import HTTPStatus
from pathlib import Path
from typing import Final

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from . import __version__
from .agents import coordinator
from .models import AnalysisReport, AnalyzeRequest
from .settings import ConfigurationError, get_cors_origins, get_frontend_dist_dir

__all__ = ["ErrorBody", "SpaStaticFiles", "app", "create_app"]

logger = logging.getLogger(__name__)

INDEX_FILE: Final = "index.html"
CONFIGURATION_ERROR_DETAIL: Final = "The service is not configured correctly."
INTERNAL_ERROR_DETAIL: Final = "The analysis could not be completed."
ALLOWED_METHODS: Final = ["GET", "POST"]
ALLOWED_HEADERS: Final = ["Content-Type"]


class ErrorBody(BaseModel):
    """Generic error body; never carries exception text."""

    detail: str


class SpaStaticFiles(StaticFiles):
    """Static file server that falls back to ``index.html`` for unknown paths.

    This lets a single-page app handle its own client-side routes on a hard refresh.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != HTTPStatus.NOT_FOUND:
                raise
            return await super().get_response(INDEX_FILE, scope)


def _has_built_frontend(frontend_dir: Path) -> bool:
    return (frontend_dir / INDEX_FILE).is_file()


def _add_health_route(application: FastAPI) -> None:
    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}


def _add_analyze_route(application: FastAPI) -> None:
    @application.post(
        "/analyze",
        response_model=AnalysisReport,
        responses={
            HTTPStatus.INTERNAL_SERVER_ERROR: {"model": ErrorBody},
            HTTPStatus.SERVICE_UNAVAILABLE: {"model": ErrorBody},
        },
    )
    async def analyze(request: AnalyzeRequest) -> AnalysisReport:
        try:
            return await coordinator.run(request.topic)
        except ConfigurationError as exc:
            logger.error("Analysis rejected, configuration error: %s", exc)
            raise HTTPException(
                status_code=HTTPStatus.SERVICE_UNAVAILABLE, detail=CONFIGURATION_ERROR_DETAIL
            ) from exc
        except Exception as exc:  # last-resort boundary: log, then answer generically
            logger.exception("Analysis failed for topic %r", request.topic)
            raise HTTPException(
                status_code=HTTPStatus.INTERNAL_SERVER_ERROR, detail=INTERNAL_ERROR_DETAIL
            ) from exc


def create_app(frontend_dir: Path | None = None) -> FastAPI:
    """Build the FastAPI application.

    Args:
        frontend_dir: Directory holding the built frontend. When omitted, ``FRONTEND_DIST_DIR``
            is used, falling back to ``apps/web/dist`` for an editable (development) install.
            Static files, with an SPA fallback to ``index.html``, are served only when the
            directory contains ``index.html``; otherwise the app starts without the mount.

    Returns:
        The configured application.

    Raises:
        ConfigurationError: If ``CORS_ALLOWED_ORIGINS`` contains the wildcard ``*``.
    """
    application = FastAPI(title="Market Intelligence Engine", version=__version__)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_methods=ALLOWED_METHODS,
        allow_headers=ALLOWED_HEADERS,
    )
    _add_health_route(application)
    _add_analyze_route(application)
    resolved_dir = frontend_dir if frontend_dir is not None else get_frontend_dist_dir()
    if resolved_dir is not None and _has_built_frontend(resolved_dir):
        application.mount("/", SpaStaticFiles(directory=resolved_dir), name="frontend")
    return application


app = create_app()
