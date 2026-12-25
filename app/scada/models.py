from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ScadaState(Base):
    """The last reading per transformer. measured_at decides whether it can still be trusted."""

    __tablename__ = "scada_states"
    __table_args__ = (
        CheckConstraint("breaker IN ('open', 'closed')"),
        CheckConstraint("alarm IN ('overload', 'high_temperature', 'gas_relay', 'earth_fault')"),
        CheckConstraint("power_changed_at <= measured_at", name="power_changed_before_reading"),
    )

    transformer_id: Mapped[int] = mapped_column(ForeignKey("transformers.id"), primary_key=True)
    energized: Mapped[bool]
    breaker: Mapped[str] = mapped_column(Text)
    oil_temperature_c: Mapped[float | None] = mapped_column(Numeric(5, 1))
    alarm: Mapped[str | None] = mapped_column(Text)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The first reading that showed the present value of energized: "no power since ...".
    power_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
