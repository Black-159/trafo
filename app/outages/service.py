from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Invalid, NotFound, violated_constraint
from app.faults import repository as faults
from app.outages import repository
from app.outages.models import Outage
from app.outages.schemas import OutageCreate, OutageRestore
from app.transformers import service as transformers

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


def restore(session: Session, outage_id: int, data: OutageRestore) -> Outage:
    restored_at = data.restored_at or datetime.now(UTC)
    outage = repository.restore_if_ongoing(session, outage_id, restored_at)
    if outage is None:
        existing = repository.get(session, outage_id)
        if existing is None:
            raise NotFound(f"Outage {outage_id} not found")
        if existing.restored_at is not None:
            raise Conflict(f"Outage {outage_id} is already restored")
        raise Invalid("restored_at must be after started_at")
    session.commit()
    return outage
