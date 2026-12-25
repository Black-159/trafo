from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.scada.models import ScadaState
from app.transformers.models import Transformer

FIELDS = ("energized", "breaker", "oil_temperature_c", "alarm", "measured_at")


def get(session: Session, transformer_id: int) -> ScadaState | None:
    return session.get(ScadaState, transformer_id)


def keep_newest(session: Session, rows: list[dict]) -> int:
    """A reading that arrives late never overwrites a newer one."""
    statement = insert(ScadaState).values(
        [row | {"power_changed_at": row["measured_at"]} for row in rows]
    )
    new = statement.excluded
    changes = {name: new[name] for name in FIELDS}
    changes["power_changed_at"] = case(
        (ScadaState.energized == new.energized, ScadaState.power_changed_at),
        else_=new.measured_at,
    )
    statement = statement.on_conflict_do_update(
        index_elements=["transformer_id"],
        set_=changes,
        where=new.measured_at > ScadaState.measured_at,
    ).returning(ScadaState.transformer_id)
    return len(session.scalars(statement).all())


def with_alarm(session: Session) -> list[int]:
    query = (
        select(ScadaState.transformer_id)
        .join(Transformer, Transformer.id == ScadaState.transformer_id)
        .where(ScadaState.alarm.is_not(None), Transformer.is_active)
    )
    return list(session.scalars(query))


def for_transformers(session: Session, ids: set[int]) -> dict[int, ScadaState]:
    query = select(ScadaState).where(ScadaState.transformer_id.in_(ids))
    return {state.transformer_id: state for state in session.scalars(query)}
