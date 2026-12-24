from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.security import RequireApiKey
from app.scada import service
from app.scada.schemas import Accepted, Readings

router = APIRouter(prefix="/api/scada", tags=["scada"], dependencies=[RequireApiKey])


@router.post("/readings")
def post_readings(readings: Readings, session: SessionDep) -> Accepted:
    return Accepted(received=len(readings), updated=service.record(session, readings))
