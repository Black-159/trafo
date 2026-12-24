from sqlalchemy.orm import Session

from app.maintenance.models import MaintenanceLog
from app.maintenance.schemas import MaintenanceCreate
from app.transformers import service as transformers


def add_log(session: Session, data: MaintenanceCreate) -> MaintenanceLog:
    transformers.get(session, data.transformer_id)
    log = MaintenanceLog(**data.model_dump(exclude_none=True))
    session.add(log)
    session.commit()
    return log
