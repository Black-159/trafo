"""Collects what a technician needs to know about one transformer before touching it."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy.orm import Session

from app.faults import repository as faults
from app.faults.models import Fault
from app.faults.schemas import FaultType
from app.field import warnings
from app.maintenance import repository as maintenance
from app.maintenance.models import MaintenanceLog
from app.outages import repository as outages
from app.outages.models import Outage
from app.scada import repository as scada
from app.scada import service as scada_service
from app.scada.schemas import ScadaView
from app.transformers.models import Transformer
from app.visits import repository as visits
from app.visits.models import SiteVisit
from app.visits.schemas import Outcome
from app.web.language import Language

RECORDS_CHECKED = 200
EVENTS_SHOWN = 8


@dataclass(frozen=True)
class Event:
    at: datetime
    title: str
    text: str


@dataclass(frozen=True)
class Isolation:
    """How far the steps before touching the equipment have come."""

    locked_by: str | None
    locked_at: datetime | None
    scada: Literal["no_power", "power", "unknown"]  # what was measured after the lock
    earthed_by: str | None
    earthed_at: datetime | None


def build(session: Session, transformer: Transformer, name: str, t: Language) -> dict:
    all_faults, _ = faults.list_page(session, None, transformer.id, RECORDS_CHECKED, 0)
    all_visits = visits.latest(session, transformer.id, RECORDS_CHECKED)
    logs = maintenance.latest(session, transformer.id, EVENTS_SHOWN)
    state = scada.get(session, transformer.id)
    scada_view = scada_service.view(state)
    on_site = visits.on_site(session, transformer.id)
    isolation = _isolation(outages.get_ongoing(session, transformer.id), scada_view, on_site)
    found = warnings.build(all_faults, all_visits, state, t)
    return {
        "transformer": transformer,
        "name": name,
        "urgent": found.urgent,
        "earlier": found.earlier,
        "scada": scada_view,
        "isolation": isolation,
        "my_visit": visits.find_on_site(session, transformer.id, name),
        "on_site": on_site,
        "open_faults": [fault for fault in all_faults if fault.closed_at is None],
        "events": _timeline(all_faults, logs, all_visits, t),
        "fault_types": get_args(FaultType),
        "outcomes": get_args(Outcome),
    }


def _isolation(
    outage: Outage | None, state: ScadaView | None, on_site: list[SiteVisit]
) -> Isolation:
    locked_at = outage.isolated_at if outage else None
    measured: Literal["no_power", "power", "unknown"] = "unknown"
    if locked_at is not None and state is not None and state.measured_at > locked_at:
        if state.energized:
            measured = "power"
        elif not state.is_stale:
            measured = "no_power"
    # Who earthed it takes the earthing away when leaving, so only people still here count.
    earthed = next((visit for visit in on_site if visit.earthed_at), None)
    return Isolation(
        locked_by=outage.isolated_by if outage else None,
        locked_at=locked_at,
        scada=measured,
        earthed_by=earthed.technician if earthed else None,
        earthed_at=earthed.earthed_at if earthed else None,
    )


def _timeline(
    all_faults: list[Fault], logs: list[MaintenanceLog], all_visits: list[SiteVisit], t: Language
) -> list[Event]:
    events = [
        Event(fault.closed_at, t.words(fault.fault_type), fault.resolution)
        for fault in all_faults
        if fault.closed_at is not None
    ]
    events += [
        Event(log.performed_at, t("Maintenance: {kind}", kind=t.words(log.kind)), log.notes)
        for log in logs
    ]
    events += [
        Event(visit.cleared_at, f"{visit.technician}: {t.words(visit.outcome)}", visit.note)
        for visit in all_visits
        # "Repaired" without a note says nothing that the closed fault does not say already.
        if visit.cleared_at is not None and (visit.note or visit.outcome != "repaired")
    ]
    return sorted(events, key=lambda event: event.at, reverse=True)[:EVENTS_SHOWN]
