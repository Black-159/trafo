"""Imports every model so Base.metadata is complete (used by Alembic and the app)."""

from app.faults.models import Fault
from app.maintenance.models import MaintenanceLog
from app.outages.models import Outage
from app.transformers.models import District, DistrictCustomerCount, Transformer

__all__ = [
    "District",
    "DistrictCustomerCount",
    "Fault",
    "MaintenanceLog",
    "Outage",
    "Transformer",
]
