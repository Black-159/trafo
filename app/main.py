import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # noqa: F401  (registers every table)
from app.control_room.pages import router as control_room_pages_router
from app.control_room.router import router as control_room_router
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import DomainError
from app.faults.router import router as faults_router
from app.field.router import router as field_router
from app.maintenance.router import router as maintenance_router
from app.outages.router import router as outages_router
from app.reports.router import router as reports_router
from app.scada.router import router as scada_router
from app.transformers.router import districts_router
from app.transformers.router import router as transformers_router
from app.web import language
from app.web.render import STATIC, render

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_settings()  # fail now, not on the first request, if a secret is missing
    yield
    get_engine().dispose()


api = FastAPI(
    title="trafo",
    description="Fault, outage and maintenance records for distribution transformers. "
    "All data is synthetic.",
    lifespan=lifespan,
)


def _error(request: Request, status: int, detail: object, text: str, **extra: object) -> Response:
    """People in a browser get a page, programs get JSON."""
    if request.url.path.startswith("/t/"):
        t = language.of(request)
        return render(request, "error.html", {"text": t(text)}, status, t)
    if request.url.path.startswith("/control-room"):
        return render(request, "error.html", {"text": text}, status)
    return JSONResponse({"detail": detail, **extra}, status_code=status)


@api.exception_handler(DomainError)
def handle_domain_error(request: Request, error: DomainError) -> Response:
    return _error(request, error.status_code, error.message, error.message, **error.extra)


@api.exception_handler(RequestValidationError)
def handle_validation_error(request: Request, error: RequestValidationError) -> Response:
    # The default handler echoes the input, which crashes on text that is not valid Unicode.
    detail = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return _error(request, 422, detail, "This address is not valid.")


@api.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/docs")


@api.get("/health", tags=["health"])
def health() -> JSONResponse:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Health check could not reach the database")
        return JSONResponse({"status": "database unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})


for router in (
    districts_router,
    transformers_router,
    faults_router,
    outages_router,
    maintenance_router,
    scada_router,
    control_room_router,
    control_room_pages_router,
    reports_router,
    field_router,
):
    api.include_router(router)
api.mount("/static", StaticFiles(directory=STATIC))
