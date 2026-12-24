import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # noqa: F401  (registers every table)
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import DomainError
from app.faults.router import router as faults_router
from app.field.router import router as field_router
from app.maintenance.router import router as maintenance_router
from app.outages.router import router as outages_router
from app.reports.router import router as reports_router
from app.transformers.router import router as transformers_router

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


@api.exception_handler(DomainError)
def handle_domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse({"detail": error.message, **error.extra}, status_code=error.status_code)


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
    transformers_router,
    faults_router,
    outages_router,
    maintenance_router,
    reports_router,
    field_router,
):
    api.include_router(router)
