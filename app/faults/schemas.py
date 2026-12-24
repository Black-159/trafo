from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.schemas import DbId, LongText, Name, PastDatetime, RequiredText

FaultType = Literal["overheating", "oil_leak", "insulation", "fuse_blown", "mechanical", "other"]


class FaultCreate(BaseModel):
    transformer_id: DbId
    fault_type: FaultType
    description: LongText = ""
    reported_by: Name
    opened_at: PastDatetime | None = None


class FaultClose(BaseModel):
    closed_by: Name
    resolution: RequiredText


class FaultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transformer_id: int
    fault_type: str
    description: str
    reported_by: str
    opened_at: datetime
    closed_at: datetime | None
    closed_by: str | None
    resolution: str | None
