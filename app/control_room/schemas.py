from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.faults.schemas import FaultOut
from app.outages.schemas import OutageOut
from app.scada.schemas import ScadaView
from app.visits.schemas import VisitOut

# In the order the operator should look at them.
Stage = Literal[
    "live_although_locked",  # SCADA measured power after the operator had locked the switch
    "power_off_requested",  # the crew waits for the operator to switch off and lock
    "live_with_crew",  # SCADA last showed power while somebody is on site
    "left_unsafe",
    "power_lost",  # SCADA shows no power and nobody has recorded an outage
    "scada_alarm",  # nobody has opened a fault for it
    "repaired",  # the operator can check, close the fault and restore power
    "crew_on_site",
    "not_repaired",
    "waiting",
]


class Situation(BaseModel):
    transformer_id: int
    code: str
    stage: Stage = "waiting"
    people_on_site: list[VisitOut]
    last_signal: VisitOut | None
    open_faults: list[FaultOut]
    ongoing_outage: OutageOut | None
    power_lost_at: datetime | None  # only while no outage is recorded
    scada: ScadaView | None
