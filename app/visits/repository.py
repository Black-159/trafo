from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.visits.models import SiteVisit


def get(session: Session, visit_id: int) -> SiteVisit | None:
    return session.get(SiteVisit, visit_id)


def on_site(session: Session, transformer_id: int) -> list[SiteVisit]:
    query = select(SiteVisit).where(
        SiteVisit.transformer_id == transformer_id, SiteVisit.cleared_at.is_(None)
    )
    return list(session.scalars(query.order_by(SiteVisit.arrived_at)))


def find_on_site(session: Session, transformer_id: int, technician: str) -> SiteVisit | None:
    return session.scalar(
        select(SiteVisit).where(
            SiteVisit.transformer_id == transformer_id,
            SiteVisit.cleared_at.is_(None),
            func.lower(SiteVisit.technician) == func.lower(technician),
        )
    )


def on_site_at(session: Session, transformer_id: int, moment: datetime) -> list[SiteVisit]:
    query = select(SiteVisit).where(
        SiteVisit.transformer_id == transformer_id,
        SiteVisit.arrived_at <= moment,
        or_(SiteVisit.cleared_at.is_(None), SiteVisit.cleared_at > moment),
    )
    return list(session.scalars(query.order_by(SiteVisit.arrived_at)))


def last_cleared(
    session: Session, transformer_id: int, since: datetime, until: datetime
) -> SiteVisit | None:
    return session.scalar(
        select(SiteVisit)
        .where(
            SiteVisit.transformer_id == transformer_id,
            SiteVisit.cleared_at >= since,
            SiteVisit.cleared_at <= until,
        )
        .order_by(SiteVisit.cleared_at.desc(), SiteVisit.id.desc())
        .limit(1)
    )


def latest(session: Session, transformer_id: int, limit: int) -> list[SiteVisit]:
    query = select(SiteVisit).where(SiteVisit.transformer_id == transformer_id)
    return list(session.scalars(query.order_by(SiteVisit.arrived_at.desc()).limit(limit)))


def clear_if_on_site(
    session: Session, visit_id: int, now: datetime, cleared_by: str, outcome: str, note: str
) -> SiteVisit | None:
    return session.scalar(
        update(SiteVisit)
        .where(SiteVisit.id == visit_id, SiteVisit.cleared_at.is_(None))
        .values(cleared_at=now, cleared_by=cleared_by, outcome=outcome, note=note)
        .returning(SiteVisit)
    )
