from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.security import RequireApiKey
from app.outages import service
from app.outages.schemas import OutageCreate, OutageOut, OutageRestore

router = APIRouter(prefix="/api/outages", tags=["outages"], dependencies=[RequireApiKey])


@router.post("", status_code=201)
def start_outage(data: OutageCreate, session: SessionDep) -> OutageOut:
    return OutageOut.model_validate(service.start_outage(session, data))


@router.post("/{outage_id}/restore")
def restore_outage(outage_id: int, data: OutageRestore, session: SessionDep) -> OutageOut:
    return OutageOut.model_validate(service.restore(session, outage_id, data))
