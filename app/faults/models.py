from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Fault(Base):
    """Open while closed_at is NULL. There is no status column that could disagree with it."""

    __tablename__ = "faults"
    __table_args__ = (
        UniqueConstraint("id", "transformer_id"),
        CheckConstraint(
            "fault_type IN ('overheating', 'oil_leak', 'insulation', "
            "'fuse_blown', 'mechanical', 'other')"
        ),
        CheckConstraint("closed_at >= opened_at", name="closed_after_opened"),
        CheckConstraint(
            "(closed_at IS NULL AND closed_by IS NULL AND resolution IS NULL) OR "
            "(closed_at IS NOT NULL AND closed_by IS NOT NULL AND resolution IS NOT NULL)",
            name="close_fields_together",
        ),
        Index(
            "uq_faults_one_open_per_type",
            "transformer_id",
            "fault_type",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_faults_transformer_opened", "transformer_id", text("opened_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    transformer_id: Mapped[int] = mapped_column(ForeignKey("transformers.id"))
    fault_type: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default="")
    reported_by: Mapped[str] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[str | None] = mapped_column(Text)
    resolution: Mapped[str | None] = mapped_column(Text)
