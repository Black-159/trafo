"""What the SCADA operator needs to see before closing a fault or restoring power."""

from typing import get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.control_room.schemas import Situation, Stage
from app.faults.models import Fault
from app.faults.schemas import FaultOut
from app.outages.models import Outage
from app.outages.schemas import OutageOut
from app.scada import repository as scada
from app.scada import service as scada_service
from app.scada.schemas import ScadaView
from app.transformers import service as transformers
from app.transformers.models import Transformer
from app.visits.models import SiteVisit
from app.visits.schemas import VisitOut

STAGES: tuple[Stage, ...] = get_args(Stage)
Grouped = dict[int, list]


def situations(session: Session) -> list[Situation]:
    """Every transformer with somebody on site, an open fault or no power."""
    ids: set[int] = set()
    for model, ended_at in (
        (SiteVisit, SiteVisit.cleared_at),
        (Fault, Fault.closed_at),
        (Outage, Outage.restored_at),
    ):
        ids.update(session.scalars(select(model.transformer_id).where(ended_at.is_(None))))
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

    query = select(Transformer.id, Transformer.code).where(Transformer.id.in_(ids))
    result = []
    for key, code in session.execute(query):
        state = scada_service.view(states.get(key))
        outage = outages.get(key, [None])[0]
        result.append(
            Situation(
                transformer_id=key,
                code=code,
                stage=_stage(key in people, signals.get(key), state),
                people_on_site=[VisitOut.model_validate(v) for v in people.get(key, [])],
                last_signal=signals.get(key),
                open_faults=[FaultOut.model_validate(f) for f in faults.get(key, [])],
                ongoing_outage=OutageOut.model_validate(outage) if outage else None,
                scada=state,
            )
        )
    return result


def _stage(has_people: bool, signal: VisitOut | None, state: ScadaView | None) -> Stage:
    if has_people:
        # An old reading counts too: last known live is not a reason to relax.
        return "live_with_crew" if state is not None and state.energized else "crew_on_site"
    if signal is None:
        return "waiting"
    return "left_unsafe" if signal.outcome == "unsafe" else signal.outcome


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
