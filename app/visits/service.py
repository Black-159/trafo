"""Signals from people at the transformer, and the two rules they put on restoring power.

A signal informs the SCADA operator. It never closes a fault and never restores power.
"""

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, violated_constraint
from app.faults import repository as faults
from app.faults.models import Fault
from app.transformers import repository as transformers
from app.visits import repository
from app.visits.models import SiteVisit
from app.visits.schemas import Clearance, OperatorClearance


def arrive(session: Session, transformer_id: int, technician: str) -> SiteVisit:
    # Restoring power takes the same lock, so the two can never pass each other unseen.
    transformers.lock(session, transformer_id)
    visit = SiteVisit(
        transformer_id=transformer_id, technician=technician, arrived_at=datetime.now(UTC)
    )
    session.add(visit)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if violated_constraint(error) == "uq_site_visits_one_open_per_technician":
            raise Conflict(f"{technician} is already on site") from error
        raise
    return visit


def clear(session: Session, transformer_id: int, technician: str, data: Clearance) -> SiteVisit:
    """A technician reports being clear, for their own visit only and never for a colleague."""
    visit = repository.find_on_site(session, transformer_id, technician)
    if visit is None:
        raise NotFound(f"{technician} is not on site here")
    return _mark_clear(session, visit, technician, data.outcome, data.note)


def clear_for_someone(session: Session, visit_id: int, data: OperatorClearance) -> SiteVisit:
    """The operator marks somebody as clear after talking to them, e.g. when a phone is dead."""
    visit = repository.get(session, visit_id)
    if visit is None:
        raise NotFound(f"Visit {visit_id} not found")
    return _mark_clear(session, visit, data.operator, data.outcome, data.note)


def _mark_clear(
    session: Session, visit: SiteVisit, cleared_by: str, outcome: str, note: str
) -> SiteVisit:
    transformers.lock(session, visit.transformer_id)
    cleared = repository.clear_if_on_site(
        session, visit.id, datetime.now(UTC), cleared_by, outcome, note
    )
    if cleared is None:
        raise Conflict(f"{visit.technician} is already clear")
    if outcome != "repaired":
        _keep_problem_visible(session, cleared)
    session.commit()
    return cleared


def _keep_problem_visible(session: Session, visit: SiteVisit) -> None:
    """A problem that remains needs an open fault, otherwise it would leave the operator's list."""
    _, open_count = faults.list_page(session, "open", visit.transformer_id, 1, 0)
    if open_count:
        return
    fault = Fault(
        transformer_id=visit.transformer_id,
        fault_type="other",
        description=visit.note,
        reported_by=visit.technician,
        opened_at=visit.arrived_at,
    )
    try:
        with session.begin_nested():
            session.add(fault)
    except IntegrityError as error:
        # Somebody reported the same kind of fault in this very moment. That one is enough.
        if violated_constraint(error) != "uq_faults_one_open_per_type":
            raise


def require_nobody_on_site(session: Session, transformer_id: int, moment: datetime) -> None:
    """Call with the transformer locked, in the transaction that records the return of power."""
    crew = repository.on_site_at(session, transformer_id, moment)
    if crew:
        names = [visit.technician for visit in crew]
        raise Conflict(
            f"Power cannot be restored: {', '.join(names)} on site", people_on_site=names
        )


def require_unsafe_was_noticed(
    session: Session, transformer_id: int, since: datetime, moment: datetime, acknowledged: bool
) -> None:
    """The operator may overrule an 'unsafe' signal, but not by accident."""
    last = repository.last_cleared(session, transformer_id, since, moment)
    if last is not None and last.outcome == "unsafe" and not acknowledged:
        raise Conflict(
            f"{last.technician} marked this site unsafe: {last.note}", needs="unsafe_acknowledged"
        )
