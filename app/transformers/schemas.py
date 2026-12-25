from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class DistrictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class TransformerOut(BaseModel):
    """qr_token is left out on purpose: reads are public, the token is not."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    district_id: int
    rated_power_kva: int
    customer_count: int
    installed_on: date
    is_active: bool
    generation_kw: int


class HistoryEvent(BaseModel):
    type: Literal["fault", "outage", "maintenance"]
    at: datetime
    record: dict[str, Any]
