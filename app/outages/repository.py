from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.outages.models import Outage


def get(session: Session, outage_id: int) -> Outage | None:
    return session.get(Outage, outage_id)


def latest(session: Session, transformer_id: int, limit: int) -> list[Outage]:
    query = select(Outage).where(Outage.transformer_id == transformer_id)
    return list(session.scalars(query.order_by(Outage.started_at.desc()).limit(limit)))


def list_page(
    session: Session, ongoing: bool | None, transformer_id: int | None, limit: int, offset: int
) -> tuple[list[Outage], int]:
    query = select(Outage)
    if ongoing is not None:
        query = query.where(Outage.restored_at.is_(None) == ongoing)
    if transformer_id is not None:
        query = query.where(Outage.transformer_id == transformer_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = (Outage.started_at.desc(), Outage.id.desc())
    return list(session.scalars(query.order_by(*order).limit(limit).offset(offset))), total


def restore_if_ongoing(session: Session, outage_id: int, restored_at: datetime) -> Outage | None:
    return session.scalar(
        update(Outage)
        .where(
            Outage.id == outage_id,
            Outage.restored_at.is_(None),
            Outage.started_at < restored_at,
        )
        .values(restored_at=restored_at)
        .returning(Outage)
    )
