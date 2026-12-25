from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.schemas import DbId, Limit, Offset, Page
from app.core.security import RequireApiKey
from app.outages import repository, service
from app.outages.schemas import OutageCreate, OutageIsolate, OutageOut, OutageRestore

router = APIRouter(prefix="/api/outages", tags=["outages"])


@router.post("", status_code=201, dependencies=[RequireApiKey])
def start_outage(data: OutageCreate, session: SessionDep) -> OutageOut:
    return OutageOut.model_validate(service.start_outage(session, data))


@router.get("")
def list_outages(
    session: SessionDep,
    ongoing: bool | None = None,
    transformer_id: DbId | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[OutageOut]:
    items, total = repository.list_page(session, ongoing, transformer_id, limit, offset)
    return Page(
        items=[OutageOut.model_validate(o) for o in items], total=total, limit=limit, offset=offset
    )


@router.post("/{outage_id}/isolate", dependencies=[RequireApiKey])
def confirm_isolation(outage_id: DbId, data: OutageIsolate, session: SessionDep) -> OutageOut:
    return OutageOut.model_validate(service.confirm_isolation(session, outage_id, data))


@router.post("/{outage_id}/restore", dependencies=[RequireApiKey])
def restore_outage(outage_id: DbId, data: OutageRestore, session: SessionDep) -> OutageOut:
    return OutageOut.model_validate(service.restore(session, outage_id, data))
