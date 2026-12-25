from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class SiteVisit(Base):
    """A person at the transformer. While cleared_at is NULL, power must not be restored."""

    __tablename__ = "site_visits"
    __table_args__ = (
        CheckConstraint("outcome IN ('repaired', 'not_repaired', 'unsafe')"),
        CheckConstraint("cleared_at >= arrived_at", name="cleared_after_arrived"),
        CheckConstraint("power_off_requested_at >= arrived_at", name="requested_after_arrived"),
        CheckConstraint("earthed_at >= arrived_at", name="earthed_after_arrived"),
        CheckConstraint(
            "(cleared_at IS NULL AND cleared_by IS NULL AND outcome IS NULL) OR "
            "(cleared_at IS NOT NULL AND cleared_by IS NOT NULL AND outcome IS NOT NULL)",
            name="clear_fields_together",
        ),
        Index(
            "uq_site_visits_one_open_per_technician",
            "transformer_id",
            text("lower(technician)"),
            unique=True,
            postgresql_where=text("cleared_at IS NULL"),
        ),
        Index("ix_site_visits_transformer", "transformer_id", text("arrived_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    transformer_id: Mapped[int] = mapped_column(ForeignKey("transformers.id"))
    technician: Mapped[str] = mapped_column(Text)
    arrived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleared_by: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    power_off_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    earthed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
