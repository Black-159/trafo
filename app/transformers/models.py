import uuid
from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class District(Base):
    __tablename__ = "districts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class DistrictCustomerCount(Base):
    """Customers served by the whole district in a month: the SAIDI/SAIFI denominator."""

    __tablename__ = "district_customer_counts"
    __table_args__ = (
        CheckConstraint("customer_count > 0"),
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="month_is_first_day"),
    )

    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id"), primary_key=True)
    month: Mapped[date] = mapped_column(primary_key=True)
    customer_count: Mapped[int]


class Transformer(Base):
    __tablename__ = "transformers"
    __table_args__ = (
        CheckConstraint("rated_power_kva > 0"),
        CheckConstraint("customer_count >= 0"),
        CheckConstraint("generation_kw >= 0"),
        Index("ix_transformers_district", "district_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    qr_token: Mapped[uuid.UUID] = mapped_column(unique=True, server_default=func.gen_random_uuid())
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id"))
    rated_power_kva: Mapped[int]
    customer_count: Mapped[int]
    installed_on: Mapped[date]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    # Solar panels and generators on the customer side, which can feed the transformer backwards.
    generation_kw: Mapped[int] = mapped_column(server_default=text("0"))
