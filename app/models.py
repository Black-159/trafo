"""Imports every model so Base.metadata is complete (used by Alembic and the app)."""

from app.faults.models import Fault
from app.maintenance.models import MaintenanceLog
from app.outages.models import Outage
from app.scada.models import ScadaState
from app.transformers.models import District, DistrictCustomerCount, Transformer
from app.visits.models import SiteVisit

__all__ = [
    "District",
    "DistrictCustomerCount",
    "Fault",
    "MaintenanceLog",
    "Outage",
    "ScadaState",
    "SiteVisit",
    "Transformer",
]
