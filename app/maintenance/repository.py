from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.maintenance.models import MaintenanceLog


def latest(session: Session, transformer_id: int, limit: int) -> list[MaintenanceLog]:
    query = select(MaintenanceLog).where(MaintenanceLog.transformer_id == transformer_id)
    return list(session.scalars(query.order_by(MaintenanceLog.performed_at.desc()).limit(limit)))


def list_page(
    session: Session, transformer_id: int | None, limit: int, offset: int
) -> tuple[list[MaintenanceLog], int]:
    query = select(MaintenanceLog)
    if transformer_id is not None:
        query = query.where(MaintenanceLog.transformer_id == transformer_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = (MaintenanceLog.performed_at.desc(), MaintenanceLog.id.desc())
    return list(session.scalars(query.order_by(*order).limit(limit).offset(offset))), total
