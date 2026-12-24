from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.security import RequireApiKey
from app.maintenance import service
from app.maintenance.schemas import MaintenanceCreate, MaintenanceOut

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"], dependencies=[RequireApiKey])


@router.post("", status_code=201)
def add_maintenance(data: MaintenanceCreate, session: SessionDep) -> MaintenanceOut:
    return MaintenanceOut.model_validate(service.add_log(session, data))
