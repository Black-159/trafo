from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.scada import repository
from app.scada.models import ScadaState
from app.scada.schemas import Reading, ScadaView

STALE_AFTER = timedelta(minutes=5)


def record(session: Session, readings: list[Reading]) -> int:
    now = datetime.now(UTC)
    newest: dict[int, Reading] = {}
    for reading in readings:
        known = newest.get(reading.transformer_id)
        if known is None or reading.measured_at > known.measured_at:
            newest[reading.transformer_id] = reading
    # Sorted, so two batches lock rows in the same order and cannot deadlock.
    rows = [newest[key].model_dump() for key in sorted(newest)]
    for row in rows:
        # A source whose clock runs ahead must not make its readings look fresh for longer.
        row["measured_at"] = min(row["measured_at"], now)
    try:
        updated = repository.keep_newest(session, rows)
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise NotFound("The batch contains an unknown transformer; nothing was saved") from error
    return updated


def shows_power_after(state: ScadaState | ScadaView | None, moment: datetime) -> bool:
    """Power was measured later than this moment, for example after somebody switched it off."""
    return state is not None and state.energized and state.measured_at > moment


def view(state: ScadaState | None) -> ScadaView | None:
    if state is None:
        return None
    age = datetime.now(UTC) - state.measured_at
    return ScadaView(
        energized=state.energized,
        breaker=state.breaker,
        oil_temperature_c=state.oil_temperature_c,
        alarm=state.alarm,
        measured_at=state.measured_at,
        power_changed_at=state.power_changed_at,
        age_seconds=max(0, int(age.total_seconds())),
        is_stale=age > STALE_AFTER,
        stale_after_seconds=int(STALE_AFTER.total_seconds()),
    )
