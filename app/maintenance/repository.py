from sqlalchemy import select
from sqlalchemy.orm import Session

from app.maintenance.models import MaintenanceLog


def latest(session: Session, transformer_id: int, limit: int) -> list[MaintenanceLog]:
    query = select(MaintenanceLog).where(MaintenanceLog.transformer_id == transformer_id)
    return list(session.scalars(query.order_by(MaintenanceLog.performed_at.desc()).limit(limit)))
