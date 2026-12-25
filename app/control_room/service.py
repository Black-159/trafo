"""What the SCADA operator needs to see before closing a fault or restoring power."""

from typing import get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.control_room.schemas import Situation, Stage
from app.faults.models import Fault
from app.faults.schemas import FaultOut
from app.outages import repository as outage_repository
from app.outages.models import Outage
from app.outages.schemas import OutageOut
from app.scada import repository as scada
from app.scada import service as scada_service
from app.transformers import service as transformers
from app.transformers.models import Transformer
from app.visits.models import SiteVisit
from app.visits.schemas import VisitOut

STAGES: tuple[Stage, ...] = get_args(Stage)
Grouped = dict[int, list]


def situations(session: Session) -> list[Situation]:
    """Every transformer with somebody on site, an open fault, no power or a SCADA alarm."""
    ids: set[int] = set()
    for model, ended_at in (
        (SiteVisit, SiteVisit.cleared_at),
        (Fault, Fault.closed_at),
        (Outage, Outage.restored_at),
    ):
        ids.update(session.scalars(select(model.transformer_id).where(ended_at.is_(None))))
    # SCADA may be the first to know. Nobody has to report anything for these to appear.
    ids.update(outage_repository.unrecorded_losses(session), scada.with_alarm(session))
    rows = _build(session, ids) if ids else []
    return sorted(rows, key=lambda row: (STAGES.index(row.stage), row.code))


def situation(session: Session, transformer_id: int) -> Situation:
    transformers.get(session, transformer_id)
    return _build(session, {transformer_id})[0]


def _build(session: Session, ids: set[int]) -> list[Situation]:
    people = _open_rows(session, ids, SiteVisit, SiteVisit.cleared_at, SiteVisit.arrived_at)
    faults = _open_rows(session, ids, Fault, Fault.closed_at, Fault.opened_at)
    outages = _open_rows(session, ids, Outage, Outage.restored_at, Outage.started_at)
    signals = _last_signals(session, people, faults, outages)
    states = scada.for_transformers(session, ids)
    losses = outage_repository.unrecorded_losses(session, ids)

    query = select(Transformer.id, Transformer.code).where(Transformer.id.in_(ids))
    result = []
    for key, code in session.execute(query):
        outage = outages.get(key, [None])[0]
        row = Situation(
            transformer_id=key,
            code=code,
            people_on_site=[VisitOut.model_validate(v) for v in people.get(key, [])],
            last_signal=signals.get(key),
            open_faults=[FaultOut.model_validate(f) for f in faults.get(key, [])],
            ongoing_outage=OutageOut.model_validate(outage) if outage else None,
            power_lost_at=losses.get(key),
            scada=scada_service.view(states.get(key)),
        )
        row.stage = _stage(row)
        result.append(row)
    return result


def _stage(row: Situation) -> Stage:
    """The first thing that applies. An old reading counts too: last known live is a warning."""
    locked_at = row.ongoing_outage.isolated_at if row.ongoing_outage else None
    if locked_at is not None and scada_service.shows_power_after(row.scada, locked_at):
        return "live_although_locked"
    if row.people_on_site:
        if locked_at is None and any(v.power_off_requested_at for v in row.people_on_site):
            return "power_off_requested"
        # A crew that tested and earthed knows better than a reading from before the lock.
        earthed = any(visit.earthed_at for visit in row.people_on_site)
        is_live = row.scada is not None and row.scada.energized and not earthed
        return "live_with_crew" if is_live else "crew_on_site"
    if row.last_signal is not None and row.last_signal.outcome == "unsafe":
        return "left_unsafe"
    if row.power_lost_at is not None:
        return "power_lost"
    if row.scada is not None and row.scada.alarm and not row.open_faults:
        return "scada_alarm"
    return row.last_signal.outcome if row.last_signal else "waiting"


def _open_rows(session: Session, ids: set[int], model, ended_at, order) -> Grouped:
    query = select(model).where(model.transformer_id.in_(ids), ended_at.is_(None)).order_by(order)
    groups: Grouped = {}
    for row in session.scalars(query):
        groups.setdefault(row.transformer_id, []).append(row)
    return groups


def _last_signals(
    session: Session, people: Grouped, faults: Grouped, outages: Grouped
) -> dict[int, VisitOut]:
    """The newest signal per transformer, ignoring those from before the current trouble."""
    since: dict[int, object] = {}
    for groups, field in ((people, "arrived_at"), (faults, "opened_at"), (outages, "started_at")):
        for key, rows in groups.items():
            start = getattr(rows[0], field)
            since[key] = min(since.get(key, start), start)
    if not since:
        return {}
    query = (
        select(SiteVisit)
        .where(SiteVisit.transformer_id.in_(since), SiteVisit.cleared_at >= min(since.values()))
        .order_by(SiteVisit.cleared_at, SiteVisit.id)
    )
    return {
        visit.transformer_id: VisitOut.model_validate(visit)  # the newest one wins
        for visit in session.scalars(query)
        if visit.cleared_at >= since[visit.transformer_id]
    }
