from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StringConstraints

EARLIEST = datetime(1950, 1, 1, tzinfo=UTC)


def _plausible_past(value: datetime) -> datetime:
    if value < EARLIEST:
        raise ValueError("is too far in the past")
    # Five minutes of tolerance for phones whose clock runs ahead.
    if value > datetime.now(UTC) + timedelta(minutes=5):
        raise ValueError("must not be in the future")
    return value


def _no_nul(value: str) -> str:
    # PostgreSQL text cannot store NUL, so it has to be refused here.
    if "\x00" in value:
        raise ValueError("must not contain NUL characters")
    return value


# Fits a BIGINT column. Without the limit a huge id reaches PostgreSQL and becomes a 500.
DbId = Annotated[int, Field(ge=1, le=2**63 - 1)]
NoNul = AfterValidator(_no_nul)
PastDatetime = Annotated[AwareDatetime, AfterValidator(_plausible_past)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), NoNul]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000), NoNul]
RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), NoNul
]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
