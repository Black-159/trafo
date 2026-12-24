"""Collects what a technician needs to know about one transformer before touching it."""

from dataclasses import dataclass
from datetime import datetime
from typing import get_args

from sqlalchemy.orm import Session

from app.faults import repository as faults
from app.faults.models import Fault
from app.faults.schemas import FaultType
from app.field import warnings
from app.maintenance import repository as maintenance
from app.maintenance.models import MaintenanceLog
from app.scada import repository as scada
from app.scada import service as scada_service
from app.transformers.models import Transformer
from app.visits import repository as visits
from app.visits.models import SiteVisit
from app.visits.schemas import Outcome
from app.web.render import words

RECORDS_CHECKED = 200
EVENTS_SHOWN = 8


@dataclass(frozen=True)
class Event:
    at: datetime
    title: str
    text: str


def build(session: Session, transformer: Transformer, name: str) -> dict:
    all_faults, _ = faults.list_page(session, None, transformer.id, RECORDS_CHECKED, 0)
    all_visits = visits.latest(session, transformer.id, RECORDS_CHECKED)
    logs = maintenance.latest(session, transformer.id, EVENTS_SHOWN)
    state = scada.get(session, transformer.id)
    found = warnings.build(all_faults, all_visits, state)
    return {
        "transformer": transformer,
        "name": name,
        "urgent": found.urgent,
        "earlier": found.earlier,
        "scada": scada_service.view(state),
        "my_visit": visits.find_on_site(session, transformer.id, name),
        "on_site": visits.on_site(session, transformer.id),
        "open_faults": [fault for fault in all_faults if fault.closed_at is None],
        "events": _timeline(all_faults, logs, all_visits),
        "fault_types": get_args(FaultType),
        "outcomes": get_args(Outcome),
    }


def _timeline(
    all_faults: list[Fault], logs: list[MaintenanceLog], all_visits: list[SiteVisit]
) -> list[Event]:
    events = [
        Event(fault.closed_at, words(fault.fault_type), fault.resolution)
        for fault in all_faults
        if fault.closed_at is not None
    ]
    events += [
        Event(log.performed_at, f"Maintenance: {words(log.kind)}", log.notes) for log in logs
    ]
    events += [
        Event(visit.cleared_at, f"{visit.technician}: {words(visit.outcome)}", visit.note)
        for visit in all_visits
        # "Repaired" without a note says nothing that the closed fault does not say already.
        if visit.cleared_at is not None and (visit.note or visit.outcome != "repaired")
    ]
    return sorted(events, key=lambda event: event.at, reverse=True)[:EVENTS_SHOWN]
