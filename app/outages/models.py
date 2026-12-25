from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Outage(Base):
    """Not the same as Fault: planned outages have none, and power can return before repair."""

    __tablename__ = "outages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    transformer_id: Mapped[int] = mapped_column(ForeignKey("transformers.id"))
    fault_id: Mapped[int | None] = mapped_column(BigInteger)
    is_planned: Mapped[bool]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    restored_by: Mapped[str | None] = mapped_column(Text)
    affected_customers: Mapped[int]
    # The operator's word that the switch is open and locked. An outage alone does not say that.
    isolated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    isolated_by: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        ForeignKeyConstraint(
            ["fault_id", "transformer_id"], ["faults.id", "faults.transformer_id"]
        ),
        CheckConstraint("affected_customers > 0"),
        CheckConstraint("restored_at > started_at", name="restored_after_started"),
        CheckConstraint(
            "restored_by IS NULL OR restored_at IS NOT NULL", name="restored_by_needs_time"
        ),
        CheckConstraint("NOT (is_planned AND fault_id IS NOT NULL)", name="planned_has_no_fault"),
        CheckConstraint(
            "(isolated_at IS NULL) = (isolated_by IS NULL)", name="isolation_fields_together"
        ),
        CheckConstraint(
            "isolated_at >= started_at AND isolated_at <= restored_at",
            name="isolated_during_outage",
        ),
        ExcludeConstraint(
            (transformer_id, "="),
            (func.tstzrange(started_at, restored_at), "&&"),
            name="no_overlapping_outages",
            using="gist",
        ),
        Index("ix_outages_started", "started_at"),
        Index("ix_outages_fault", "fault_id"),
    )
