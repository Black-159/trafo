from typing import Annotated

from fastapi import APIRouter, Query

from app.core.db import SessionDep
from app.core.schemas import DbId, Limit
from app.reports import service
from app.reports.schemas import ReliabilityReport, WorstTransformer

router = APIRouter(prefix="/api/reports", tags=["reports"])

MONTH = r"^20\d{2}-(0[1-9]|1[0-2])$"
From = Annotated[str, Query(alias="from", pattern=MONTH, examples=["2026-01"])]
To = Annotated[str, Query(alias="to", pattern=MONTH, examples=["2026-03"])]


@router.get("/reliability")
def reliability(session: SessionDep, district_id: DbId, from_: From, to: To) -> ReliabilityReport:
    return service.reliability(session, district_id, service.Period(from_, to))


@router.get("/worst-transformers")
def worst_transformers(
    session: SessionDep, from_: From, to: To, limit: Limit = 10
) -> list[WorstTransformer]:
    return service.worst_transformers(session, service.Period(from_, to), limit)
