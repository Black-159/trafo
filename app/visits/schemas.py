from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator

from app.core.schemas import LongText, Name, RequiredText

Outcome = Literal["repaired", "not_repaired", "unsafe"]


class Clearance(BaseModel):
    """Sent by the technician from the field page."""

    outcome: Outcome
    note: LongText
    everyone_clear: Literal["yes"]

    @field_validator("note")
    @classmethod
    def problems_need_a_note(cls, value: str, info: ValidationInfo) -> str:
        if not value and info.data.get("outcome") in ("not_repaired", "unsafe"):
            raise ValueError("is needed when the problem remains")
        return value


class Earthing(BaseModel):
    """Sent by the technician. One tick per step, so that no step is confirmed by habit."""

    tested: Literal["yes"]
    earthed: Literal["yes"]
    covered: Literal["yes"]


class OperatorClearance(BaseModel):
    """Sent by the operator for somebody else, so the note has to say how it was confirmed."""

    operator: Name
    outcome: Outcome
    note: RequiredText
    # Needed when that person had earthed the transformer.
    earthing_removed: bool = False


class VisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transformer_id: int
    technician: str
    arrived_at: datetime
    cleared_at: datetime | None
    cleared_by: str | None
    outcome: str | None
    note: str
    power_off_requested_at: datetime | None
    earthed_at: datetime | None
