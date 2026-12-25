from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Invalid, NotFound, violated_constraint
from app.faults import repository as faults
from app.outages import repository
from app.outages.models import Outage
from app.outages.schemas import OutageCreate, OutageIsolate, OutageRestore
from app.scada import repository as scada
from app.scada import service as scada_service
from app.transformers import repository as transformer_repository
from app.transformers import service as transformers
from app.visits import service as visits

MAX_REPORTING_DELAY = timedelta(hours=24)


def start_outage(session: Session, data: OutageCreate) -> Outage:
    transformer = transformers.get(session, data.transformer_id)
    if data.affected_customers > transformer.customer_count:
        raise Invalid(
            f"affected_customers cannot exceed the transformer's {transformer.customer_count}"
        )
    if data.fault_id is not None:
        fault = faults.get(session, data.fault_id)
        if fault is None:
            raise NotFound(f"Fault {data.fault_id} not found")
        if fault.transformer_id != transformer.id:
            raise Conflict(f"Fault {fault.id} belongs to another transformer")
        # opened_at is when the fault was REPORTED, so the power may well have gone out earlier.
        if data.started_at < fault.opened_at - MAX_REPORTING_DELAY:
            raise Invalid("The outage started long before its fault was reported")
        if fault.closed_at is not None and data.started_at > fault.closed_at:
            raise Invalid("The outage started after its fault was closed")
    if data.restored_at is not None:
        transformer_repository.lock(session, transformer.id)
        visits.require_nobody_on_site(session, transformer.id, data.restored_at)
    return _save(session, Outage(**data.model_dump()))


def cut_power(session: Session, transformer_id: int, operator: str) -> Outage:
    """The operator switches the transformer off and locks it, so every customer loses power.

    If SCADA has already seen the power go, this records that outage from the time SCADA gives.
    """
    transformer = transformers.get(session, transformer_id)
    if transformer.customer_count == 0:
        raise Invalid("No customers are connected, so there is no outage to record")
    transformer_repository.lock(session, transformer_id)
    now = datetime.now(UTC)
    lost_at = repository.unrecorded_losses(session, {transformer_id}).get(transformer_id)
    started_at = lost_at or now
    open_faults, _ = faults.list_page(session, "open", transformer_id, 1, 0)
    cause = open_faults[0] if open_faults else None
    if cause is not None and started_at < cause.opened_at - MAX_REPORTING_DELAY:
        cause = None  # reported long after the power went, so not taken for its cause
    return _save(
        session,
        Outage(
            transformer_id=transformer_id,
            fault_id=cause.id if cause else None,
            is_planned=lost_at is None and not open_faults,
            started_at=started_at,
            affected_customers=transformer.customer_count,
            isolated_at=now,
            isolated_by=operator,
        ),
    )


def _save(session: Session, outage: Outage) -> Outage:
    session.add(outage)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if violated_constraint(error) == "no_overlapping_outages":
            raise Conflict("Overlaps another outage of this transformer") from error
        raise
    return outage


def _get_ongoing(session: Session, outage_id: int) -> Outage:
    """Locks the transformer first, so that nobody arrives, leaves or switches meanwhile."""
    outage = repository.get(session, outage_id)
    if outage is None:
        raise NotFound(f"Outage {outage_id} not found")
    transformer_repository.lock(session, outage.transformer_id)
    session.refresh(outage)
    if outage.restored_at is not None:
        raise Conflict(f"Outage {outage_id} is already restored")
    return outage


def confirm_isolation(session: Session, outage_id: int, data: OutageIsolate) -> Outage:
    """The operator states that the switch is open and locked, so the power cannot come back."""
    outage = _get_ongoing(session, outage_id)
    if outage.isolated_at is not None:
        raise Conflict(f"{outage.isolated_by} has already switched it off and locked it")
    state = scada_service.view(scada.get(session, outage.transformer_id))
    if scada_service.shows_power_after(state, outage.started_at) and not state.is_stale:
        raise Conflict("SCADA still shows power here. Switch it off first.")
    outage.isolated_at = datetime.now(UTC)
    outage.isolated_by = data.isolated_by
    session.commit()
    return outage


def restore(session: Session, outage_id: int, data: OutageRestore) -> Outage:
    outage = _get_ongoing(session, outage_id)
    # The clock is read after the lock: anyone who arrived before the lock is then seen.
    now = datetime.now(UTC)
    restored_at = data.restored_at or now
    if restored_at <= outage.started_at:
        raise Invalid("restored_at must be after started_at")
    visits.require_nobody_on_site(session, outage.transformer_id, restored_at)
    if outage.isolated_at is not None:
        # People on site rely on the lock, whatever time is given for the return of power.
        visits.require_nobody_on_site(session, outage.transformer_id, now)
        if restored_at < outage.isolated_at:
            raise Invalid("restored_at must be after the time it was locked")
    visits.require_unsafe_was_noticed(
        session, outage.transformer_id, outage.started_at, restored_at, data.unsafe_acknowledged
    )

    outage.restored_at = restored_at
    outage.restored_by = data.restored_by
    session.commit()
    return outage
