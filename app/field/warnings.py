"""Safety warnings from the transformer's own history and its last SCADA reading.

They only ever ADD caution. Nothing here may say that the equipment is safe or dead.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.faults.models import Fault
from app.scada.models import ScadaState
from app.visits.models import SiteVisit
from app.web.language import ENGLISH, Language

LOOK_BACK = timedelta(days=730)
REPEAT_WINDOW = timedelta(days=365)
REPEAT_COUNT = 3
HAZARDS = {
    "oil_leak": "Oil leak: fire and slipping hazard",
    "insulation": "Insulation fault: metal parts may be live",
    "overheating": "Overheating: burn hazard",
}
ALARMS = {
    "overload": "SCADA alarm: overload",
    "high_temperature": "SCADA alarm: high oil temperature",
    "gas_relay": "SCADA alarm: gas relay, possible internal fault",
    "earth_fault": "SCADA alarm: earth fault, metal parts may be live",
}


@dataclass(frozen=True)
class Warnings:
    urgent: list[str]  # a hazard right now
    earlier: list[str]  # something that went wrong here before


def build(
    faults: list[Fault], visits: list[SiteVisit], state: ScadaState | None, t: Language = ENGLISH
) -> Warnings:
    """Both lists must be sorted newest first."""
    now = datetime.now(UTC)
    result = Warnings([], [])

    if state is not None and state.alarm:
        result.urgent.append(t(ALARMS[state.alarm]))

    seen: set[str] = set()
    for fault in faults:
        hazard = HAZARDS.get(fault.fault_type)
        if hazard is None or fault.fault_type in seen:
            continue
        if fault.closed_at is None:
            result.urgent.append(t("{hazard}. This fault is open now.", hazard=t(hazard)))
            seen.add(fault.fault_type)
        elif now - fault.closed_at < LOOK_BACK:
            text = t(
                "{hazard}. Last seen {month}: {resolution}.",
                hazard=t(hazard),
                month=t.month(fault.closed_at),
                resolution=fault.resolution,
            )
            result.earlier.append(text)
            seen.add(fault.fault_type)

    repaired_later = False
    for visit in visits:
        if visit.outcome == "repaired":
            repaired_later = True
        elif visit.outcome == "unsafe" and now - visit.cleared_at < LOOK_BACK:
            text = t(
                "{name} marked this site unsafe in {month}: {note}.",
                name=visit.technician,
                month=t.month(visit.cleared_at),
                note=visit.note,
            )
            if repaired_later:
                result.earlier.append(f"{text} {t('A later crew reported a repair.')}")
            else:
                result.urgent.append(text)
            break

    recent = sum(now - fault.opened_at < REPEAT_WINDOW for fault in faults)
    if recent >= REPEAT_COUNT:
        result.earlier.append(
            t("{n} faults in the last 12 months. The cause may still be there.", n=recent)
        )
    return result
