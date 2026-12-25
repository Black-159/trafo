import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.transformers.models import District, Transformer


def get(session: Session, transformer_id: int) -> Transformer | None:
    return session.get(Transformer, transformer_id)


def lock(session: Session, transformer_id: int) -> None:
    """Makes others who lock the same transformer wait until this transaction ends."""
    session.execute(
        select(Transformer.id).where(Transformer.id == transformer_id).with_for_update()
    )


def get_by_token(session: Session, token: uuid.UUID) -> Transformer | None:
    return session.scalar(select(Transformer).where(Transformer.qr_token == token))


def get_by_code(session: Session, code: str) -> Transformer | None:
    query = select(Transformer).where(func.upper(Transformer.code) == code.strip().upper())
    return session.scalar(query.order_by(Transformer.id).limit(1))


def get_district(session: Session, district_id: int) -> District | None:
    return session.get(District, district_id)


def list_districts(session: Session) -> list[District]:
    return list(session.scalars(select(District).order_by(District.name)))


def list_page(
    session: Session, district_id: int | None, limit: int, offset: int
) -> tuple[list[Transformer], int]:
    query = select(Transformer)
    if district_id is not None:
        query = query.where(Transformer.district_id == district_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(Transformer.id).limit(limit).offset(offset))
    return list(rows), total
