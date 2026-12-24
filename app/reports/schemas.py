from pydantic import BaseModel


class Metrics(BaseModel):
    outage_count: int
    saidi_minutes: float
    saifi: float
    caidi_minutes: float | None


class ReliabilityReport(BaseModel):
    district_id: int
    district_name: str
    period_from: str
    period_to: str
    customers_served: float
    total: Metrics
    planned: Metrics
    unplanned: Metrics
    open_outages: int


class WorstTransformer(BaseModel):
    transformer_id: int
    code: str
    district_id: int
    fault_count: int
    mttr_hours: float | None
