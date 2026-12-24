from typing import Literal

from pydantic import BaseModel

from app.faults.schemas import FaultOut
from app.outages.schemas import OutageOut
from app.scada.schemas import ScadaView
from app.visits.schemas import VisitOut

# In the order the operator should look at them.
Stage = Literal[
    "live_with_crew",  # SCADA last showed power while somebody is on site
    "left_unsafe",
    "repaired",  # the operator can check, close the fault and restore power
    "crew_on_site",
    "not_repaired",
    "waiting",
]


class Situation(BaseModel):
    transformer_id: int
    code: str
    stage: Stage
    people_on_site: list[VisitOut]
    last_signal: VisitOut | None
    open_faults: list[FaultOut]
    ongoing_outage: OutageOut | None
    scada: ScadaView | None
