from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Invalid, NotFound, violated_constraint
from app.faults import repository as faults
from app.outages import repository
from app.outages.models import Outage
from app.outages.schemas import OutageCreate, OutageRestore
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

    outage = Outage(**data.model_dump())
    session.add(outage)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if violated_constraint(error) == "no_overlapping_outages":
            raise Conflict("Overlaps another outage of this transformer") from error
        raise
    return outage


def cut_power(session: Session, transformer_id: int) -> Outage:
    """The operator switches the transformer off, so every customer on it loses power."""
    transformer = transformers.get(session, transformer_id)
    if transformer.customer_count == 0:
        raise Invalid("No customers are connected, so there is no outage to record")
    open_faults, _ = faults.list_page(session, "open", transformer_id, 1, 0)
    return start_outage(
        session,
        OutageCreate(
            transformer_id=transformer_id,
            fault_id=open_faults[0].id if open_faults else None,
            is_planned=not open_faults,
            started_at=datetime.now(UTC),
            affected_customers=transformer.customer_count,
        ),
    )


def restore(session: Session, outage_id: int, data: OutageRestore) -> Outage:
    outage = repository.get(session, outage_id)
    if outage is None:
        raise NotFound(f"Outage {outage_id} not found")

    # Lock first, read the clock second: anyone who arrived before the lock is then seen.
    transformer_repository.lock(session, outage.transformer_id)
    session.refresh(outage)
    if outage.restored_at is not None:
        raise Conflict(f"Outage {outage_id} is already restored")
    restored_at = data.restored_at or datetime.now(UTC)
    if restored_at <= outage.started_at:
        raise Invalid("restored_at must be after started_at")
    visits.require_nobody_on_site(session, outage.transformer_id, restored_at)
    visits.require_unsafe_was_noticed(
        session, outage.transformer_id, outage.started_at, restored_at, data.unsafe_acknowledged
    )

    outage.restored_at = restored_at
    outage.restored_by = data.restored_by
    session.commit()
    return outage
