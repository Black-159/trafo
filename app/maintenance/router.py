from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.schemas import DbId, Limit, Offset, Page
from app.core.security import RequireApiKey
from app.maintenance import repository, service
from app.maintenance.schemas import MaintenanceCreate, MaintenanceOut

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])


@router.post("", status_code=201, dependencies=[RequireApiKey])
def add_maintenance(data: MaintenanceCreate, session: SessionDep) -> MaintenanceOut:
    return MaintenanceOut.model_validate(service.add_log(session, data))


@router.get("")
def list_maintenance(
    session: SessionDep, transformer_id: DbId | None = None, limit: Limit = 50, offset: Offset = 0
) -> Page[MaintenanceOut]:
    items, total = repository.list_page(session, transformer_id, limit, offset)
    return Page(
        items=[MaintenanceOut.model_validate(m) for m in items],
        total=total,
        limit=limit,
        offset=offset,
    )
