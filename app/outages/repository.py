from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.outages.models import Outage


def get(session: Session, outage_id: int) -> Outage | None:
    return session.get(Outage, outage_id)


def latest(session: Session, transformer_id: int, limit: int) -> list[Outage]:
    query = select(Outage).where(Outage.transformer_id == transformer_id)
    return list(session.scalars(query.order_by(Outage.started_at.desc()).limit(limit)))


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
