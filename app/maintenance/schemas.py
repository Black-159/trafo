from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.schemas import DbId, LongText, Name, PastDatetime


class MaintenanceCreate(BaseModel):
    transformer_id: DbId
    kind: Literal["inspection", "oil_test", "cleaning", "part_replacement"]
    notes: LongText = ""
    performed_by: Name
    performed_at: PastDatetime | None = None


class MaintenanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transformer_id: int
    kind: str
    notes: str
    performed_by: str
    performed_at: datetime
