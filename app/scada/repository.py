from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.scada.models import ScadaState

FIELDS = ("energized", "breaker", "oil_temperature_c", "alarm", "measured_at")


def get(session: Session, transformer_id: int) -> ScadaState | None:
    return session.get(ScadaState, transformer_id)


def keep_newest(session: Session, rows: list[dict]) -> int:
    """A reading that arrives late never overwrites a newer one."""
    statement = insert(ScadaState).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=["transformer_id"],
        set_={name: statement.excluded[name] for name in FIELDS},
        where=statement.excluded.measured_at > ScadaState.measured_at,
    ).returning(ScadaState.transformer_id)
    return len(session.scalars(statement).all())


def for_transformers(session: Session, ids: set[int]) -> dict[int, ScadaState]:
    query = select(ScadaState).where(ScadaState.transformer_id.in_(ids))
    return {state.transformer_id: state for state in session.scalars(query)}
