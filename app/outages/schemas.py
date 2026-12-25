from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.schemas import DbId, Name, PastDatetime


class OutageCreate(BaseModel):
    transformer_id: DbId
    fault_id: DbId | None = None
    is_planned: bool
    started_at: PastDatetime
    restored_at: PastDatetime | None = None
    affected_customers: int = Field(gt=0)

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.is_planned and self.fault_id is not None:
            raise ValueError("a planned outage cannot have a fault_id")
        if self.restored_at is not None and self.restored_at <= self.started_at:
            raise ValueError("restored_at must be after started_at")
        return self


class OutageRestore(BaseModel):
    restored_at: PastDatetime | None = None
    restored_by: Name | None = None
    # Needed when the last crew marked the site unsafe.
    unsafe_acknowledged: bool = False


class OutageIsolate(BaseModel):
    isolated_by: Name


class OutageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transformer_id: int
    fault_id: int | None
    is_planned: bool
    started_at: datetime
    restored_at: datetime | None
    restored_by: str | None
    affected_customers: int
    isolated_at: datetime | None
    isolated_by: str | None
