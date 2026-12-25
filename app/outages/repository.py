from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.outages.models import Outage
from app.scada.models import ScadaState
from app.transformers.models import Transformer


def get(session: Session, outage_id: int) -> Outage | None:
    return session.get(Outage, outage_id)


def get_ongoing(session: Session, transformer_id: int) -> Outage | None:
    # At most one: two open-ended outages of a transformer would overlap.
    return session.scalar(
        select(Outage).where(Outage.transformer_id == transformer_id, Outage.restored_at.is_(None))
    )


def unrecorded_losses(session: Session, ids: set[int] | None = None) -> dict[int, datetime]:
    """Transformers that SCADA shows without power while no outage is recorded, and since when.

    A reading from before the last recorded return of power says nothing new. If SCADA never saw
    that return, the loss counts from it, so that the two outages do not overlap.
    """
    last_return = func.max(Outage.restored_at)
    query = (
        select(ScadaState.transformer_id, func.greatest(ScadaState.power_changed_at, last_return))
        .join(Transformer, Transformer.id == ScadaState.transformer_id)
        .outerjoin(Outage, Outage.transformer_id == ScadaState.transformer_id)
        .where(ScadaState.energized.is_(False), Transformer.is_active)
        .group_by(ScadaState.transformer_id)
        .having(
            func.count(Outage.id).filter(Outage.restored_at.is_(None)) == 0,
            or_(last_return.is_(None), ScadaState.measured_at > last_return),
        )
    )
    if ids is not None:
        query = query.where(ScadaState.transformer_id.in_(ids))
    return {key: since for key, since in session.execute(query)}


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
