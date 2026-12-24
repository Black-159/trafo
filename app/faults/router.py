from typing import Literal

from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.schemas import DbId, Limit, Offset, Page
from app.core.security import RequireApiKey
from app.faults import repository, service
from app.faults.schemas import FaultClose, FaultCreate, FaultOut

router = APIRouter(prefix="/api/faults", tags=["faults"])


@router.post("", status_code=201, dependencies=[RequireApiKey])
def open_fault(data: FaultCreate, session: SessionDep) -> FaultOut:
    return FaultOut.model_validate(service.open_fault(session, data))


@router.get("")
def list_faults(
    session: SessionDep,
    status: Literal["open", "closed"] | None = None,
    transformer_id: DbId | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[FaultOut]:
    items, total = repository.list_page(session, status, transformer_id, limit, offset)
    return Page(
        items=[FaultOut.model_validate(f) for f in items], total=total, limit=limit, offset=offset
    )


@router.post("/{fault_id}/close", dependencies=[RequireApiKey])
def close_fault(fault_id: DbId, data: FaultClose, session: SessionDep) -> FaultOut:
    return FaultOut.model_validate(service.close_fault(session, fault_id, data))
