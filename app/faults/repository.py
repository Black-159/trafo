from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.faults.models import Fault


def get(session: Session, fault_id: int) -> Fault | None:
    return session.get(Fault, fault_id)


def list_page(
    session: Session,
    status: Literal["open", "closed"] | None,
    transformer_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[Fault], int]:
    query = select(Fault)
    if status == "open":
        query = query.where(Fault.closed_at.is_(None))
    elif status == "closed":
        query = query.where(Fault.closed_at.is_not(None))
    if transformer_id is not None:
        query = query.where(Fault.transformer_id == transformer_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = (Fault.opened_at.desc(), Fault.id.desc())
    return list(session.scalars(query.order_by(*order).limit(limit).offset(offset))), total


def close_if_open(session: Session, fault_id: int, closed_by: str, resolution: str) -> Fault | None:
    """One atomic UPDATE. Of many simultaneous callers only one gets a row back.

    GREATEST covers a phone clock that ran ahead when the fault was opened.
    """
    return session.scalar(
        update(Fault)
        .where(Fault.id == fault_id, Fault.closed_at.is_(None))
        .values(
            closed_at=func.greatest(func.now(), Fault.opened_at),
            closed_by=closed_by,
            resolution=resolution,
        )
        .returning(Fault)
    )
