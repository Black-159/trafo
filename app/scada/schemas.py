from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.schemas import DbId, PastDatetime


class Reading(BaseModel):
    transformer_id: DbId
    energized: bool
    breaker: Literal["open", "closed"]
    oil_temperature_c: Annotated[float, Field(ge=-60, le=300, allow_inf_nan=False)] | None = None
    alarm: Literal["overload", "high_temperature", "gas_relay", "earth_fault"] | None = None
    measured_at: PastDatetime


Readings = Annotated[list[Reading], Field(min_length=1, max_length=1000)]


class Accepted(BaseModel):
    received: int
    updated: int


class ScadaView(BaseModel):
    """The last reading, together with whether it may still be read as the current state."""

    model_config = ConfigDict(from_attributes=True)

    energized: bool
    breaker: str
    oil_temperature_c: float | None
    alarm: str | None
    measured_at: datetime
    power_changed_at: datetime
    age_seconds: int
    is_stale: bool
    stale_after_seconds: int
