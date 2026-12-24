from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import Conflict, Invalid, NotFound
from app.reports import queries
from app.reports.schemas import Metrics, ReliabilityReport, WorstTransformer
from app.transformers import repository as transformers

MAX_MONTHS = 60


def next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


@dataclass(frozen=True)
class Period:
    """Whole months. Both ends are included for the caller; `end` is exclusive for SQL."""

    first: str
    last: str

    def __post_init__(self) -> None:
        if self.start >= self.end:
            raise Invalid("'from' must not be after 'to'")
        if len(self.months) > MAX_MONTHS:
            raise Invalid(f"The period cannot exceed {MAX_MONTHS} months")

    @property
    def start(self) -> date:
        return date.fromisoformat(f"{self.first}-01")

    @property
    def end(self) -> date:
        return next_month(date.fromisoformat(f"{self.last}-01"))

    @property
    def months(self) -> list[date]:
        months, month = [], self.start
        while month < self.end:
            months.append(month)
            month = next_month(month)
        return months


def _metrics(row, customers: float) -> Metrics:
    if row is None or not row.outage_count:
        return Metrics(outage_count=0, saidi_minutes=0, saifi=0, caidi_minutes=None)
    minutes = float(row.customer_minutes)
    interruptions = int(row.customer_interruptions)
    return Metrics(
        outage_count=row.outage_count,
        saidi_minutes=round(minutes / customers, 4),
        saifi=round(interruptions / customers, 6),
        # From the raw sums, so rounding SAIDI and SAIFI does not leak in.
        caidi_minutes=round(minutes / interruptions, 4),
    )


def reliability(session: Session, district_id: int, period: Period) -> ReliabilityReport:
    district = transformers.get_district(session, district_id)
    if district is None:
        raise NotFound(f"District {district_id} not found")

    params = {"district_id": district_id, "start": period.start, "end": period.end}
    counts = {r.month: r.customer_count for r in session.execute(queries.CUSTOMER_COUNTS, params)}
    missing = [f"{m:%Y-%m}" for m in period.months if m not in counts]
    if missing:
        raise Conflict("Customer counts are missing for some months", missing_months=missing)
    customers = sum(counts.values()) / len(counts)

    rows = {r.is_planned: r for r in session.execute(queries.INTERRUPTIONS, params)}
    return ReliabilityReport(
        district_id=district.id,
        district_name=district.name,
        period_from=period.first,
        period_to=period.last,
        customers_served=round(customers, 2),
        total=_metrics(rows.get(None), customers),
        planned=_metrics(rows.get(True), customers),
        unplanned=_metrics(rows.get(False), customers),
        open_outages=session.scalar(queries.OPEN_OUTAGES, params) or 0,
    )


def worst_transformers(session: Session, period: Period, limit: int) -> list[WorstTransformer]:
    params = {"start": period.start, "end": period.end, "limit": limit}
    rows = session.execute(queries.WORST_TRANSFORMERS, params).mappings()
    return [WorstTransformer(**row) for row in rows]
