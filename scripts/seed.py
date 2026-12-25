"""Synthetic data. The same --seed always produces the same rows, QR tokens included.

Every rate below is an assumption for a believable demo, not a measurement of a real grid.

    python -m scripts.seed --seed 42 [--reset]
"""

import argparse
import math
import random
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.localtime import ISTANBUL
from app.models import (
    District,
    DistrictCustomerCount,
    Fault,
    MaintenanceLog,
    Outage,
    SiteVisit,
    Transformer,
)

MONTHS = [date(2024 + (11 + i) // 12, (11 + i) % 12 + 1, 1) for i in range(24)]  # 2024-12..2026-11
DISTRICTS = ["Alfa", "Beta", "Gama", "Delta", "Epsilon", "Zeta"]
TRANSFORMER_COUNT = 300
TROUBLED_COUNT = 12
FAULT_TYPES = ["overheating", "oil_leak", "insulation", "fuse_blown", "mechanical", "other"]
FAULT_WEIGHTS = [20, 15, 15, 30, 10, 10]
RESOLUTIONS = {
    "overheating": "Load rebalanced",
    "oil_leak": "Gasket replaced, oil topped up",
    "insulation": "Bushing replaced",
    "fuse_blown": "Fuse replaced",
    "mechanical": "Connection tightened",
    "other": "Inspected and cleared",
}
MAINTENANCE_KINDS = ["inspection", "oil_test", "cleaning", "part_replacement"]
FAILED_VISITS = {
    "not_repaired": ["Waiting for a spare part", "Access road was blocked"],
    "unsafe": ["Earthing cable is damaged", "Cover is loose, live parts can be reached"],
}


@dataclass
class Dataset:
    """Plain rows. Ids are assigned here so that tests can check them without the database."""

    districts: list[dict] = field(default_factory=list)
    counts: list[dict] = field(default_factory=list)
    transformers: list[dict] = field(default_factory=list)
    faults: list[dict] = field(default_factory=list)
    outages: list[dict] = field(default_factory=list)
    maintenance: list[dict] = field(default_factory=list)
    visits: list[dict] = field(default_factory=list)
    troubled_ids: set[int] = field(default_factory=set)
    skipped: int = 0


def _poisson(rng: random.Random, mean: float) -> int:
    count, probability, threshold = 0, 1.0, math.exp(-mean)
    while (probability := probability * rng.random()) > threshold:
        count += 1
    return count


def _moment(rng: random.Random, month: date) -> datetime:
    start = datetime(month.year, month.month, 1, tzinfo=ISTANBUL)
    return start + timedelta(minutes=rng.randrange(28 * 24 * 60))


def generate(seed: int) -> Dataset:
    rng = random.Random(seed)
    data = Dataset()
    data.troubled_ids = set(rng.sample(range(1, TRANSFORMER_COUNT + 1), TROUBLED_COUNT))
    data.districts = [{"id": i, "name": name} for i, name in enumerate(DISTRICTS, 1)]

    for number in range(1, TRANSFORMER_COUNT + 1):
        kva = rng.choice([100, 250, 400, 630, 1000])
        installed = date(2024 - rng.randint(0, 34), rng.randint(1, 11), 1)
        data.transformers.append(
            {
                "id": number,
                "code": f"DEMO-{number:04d}",
                "qr_token": uuid.UUID(int=rng.getrandbits(128), version=4),
                "district_id": (number - 1) % len(DISTRICTS) + 1,
                "rated_power_kva": kva,
                "customer_count": int(kva * 1.2),
                "installed_on": installed,
            }
        )
    for district in data.districts:
        served = sum(
            t["customer_count"] for t in data.transformers if t["district_id"] == district["id"]
        )
        data.counts += [
            {"district_id": district["id"], "month": month, "customer_count": served}
            for month in MONTHS
        ]

    for transformer in data.transformers:
        _add_history(rng, data, transformer)
    _add_open_records(rng, data)
    # Their own generators: what was added later leaves the older rows as they were.
    _add_visits(random.Random(f"visits-{seed}"), data)
    _add_generation(random.Random(f"generation-{seed}"), data)
    return data


def _add_outage(
    rng: random.Random,
    data: Dataset,
    transformer: dict,
    fault_id: int | None,
    planned: bool,
    start: datetime,
    end: datetime | None,
) -> bool:
    """Skips an outage that would overlap, because the database would reject it."""
    for other in data.outages:
        if other["transformer_id"] != transformer["id"]:
            continue
        if (end is None or other["started_at"] < end) and start < other["restored_at"]:
            data.skipped += 1
            return False
    data.outages.append(
        {
            "id": len(data.outages) + 1,
            "transformer_id": transformer["id"],
            "fault_id": fault_id,
            "is_planned": planned,
            "started_at": start,
            "restored_at": end,
            "affected_customers": max(1, int(transformer["customer_count"] * rng.uniform(0.3, 1))),
        }
    )
    return True


def _add_history(rng: random.Random, data: Dataset, transformer: dict) -> None:
    age = 2025 - transformer["installed_on"].year
    age_factor = min(2.0, max(0.5, 1 + (age - 10) / 20))
    trouble_factor = 6 if transformer["id"] in data.troubled_ids else 1

    for month in MONTHS:
        season_factor = 1.6 if month.month in (6, 7, 8) else 1
        rate = 0.4 / 12 * age_factor * season_factor * trouble_factor
        for _ in range(_poisson(rng, rate)):
            opened = _moment(rng, month)
            restored = opened + timedelta(minutes=round(rng.lognormvariate(math.log(75), 0.7)) + 1)
            closed = restored + timedelta(minutes=rng.randint(0, 360))
            kind = rng.choices(FAULT_TYPES, FAULT_WEIGHTS)[0]
            technician = f"tech-{rng.randint(1, 8)}"
            fault_id = len(data.faults) + 1
            data.faults.append(
                {
                    "id": fault_id,
                    "transformer_id": transformer["id"],
                    "fault_type": kind,
                    "description": "",
                    "reported_by": technician,
                    "opened_at": opened,
                    "closed_at": closed,
                    "closed_by": technician,
                    "resolution": RESOLUTIONS[kind],
                }
            )
            if rng.random() < 0.85:
                _add_outage(rng, data, transformer, fault_id, False, opened, restored)
        for _ in range(_poisson(rng, 0.5 / 12)):
            start = _moment(rng, month)
            end = start + timedelta(minutes=rng.randint(60, 240))
            _add_outage(rng, data, transformer, None, True, start, end)
        for _ in range(_poisson(rng, 0.3 / 12)):  # short interruptions, must not reach SAIDI
            start = _moment(rng, month)
            end = start + timedelta(seconds=rng.randint(60, 180))
            _add_outage(rng, data, transformer, None, False, start, end)
        for _ in range(_poisson(rng, 1 / 12)):
            data.maintenance.append(
                {
                    "transformer_id": transformer["id"],
                    "kind": rng.choice(MAINTENANCE_KINDS),
                    "notes": "",
                    "performed_by": f"tech-{rng.randint(1, 8)}",
                    "performed_at": _moment(rng, month),
                }
            )


def _add_open_records(rng: random.Random, data: Dataset) -> None:
    """Five open faults, two of them with power still out, after all other history."""
    for index, transformer in enumerate(rng.sample(data.transformers, 5)):
        opened = datetime(2026, 11, 30, 8 + index, tzinfo=ISTANBUL)
        fault_id = len(data.faults) + 1
        data.faults.append(
            {
                "id": fault_id,
                "transformer_id": transformer["id"],
                "fault_type": rng.choices(FAULT_TYPES, FAULT_WEIGHTS)[0],
                "description": "Waiting for a crew",
                "reported_by": f"tech-{rng.randint(1, 8)}",
                "opened_at": opened,
                "closed_at": None,
                "closed_by": None,
                "resolution": None,
            }
        )
        if index < 2:
            _add_outage(rng, data, transformer, fault_id, False, opened, None)


def _add_visits(rng: random.Random, data: Dataset) -> None:
    """A crew for every repaired outage. Everyone leaves before the power returns."""
    faults = {fault["id"]: fault for fault in data.faults}
    for outage in data.outages:
        fault = faults.get(outage["fault_id"])
        if fault is None or outage["restored_at"] is None:
            continue
        start, length = outage["started_at"], outage["restored_at"] - outage["started_at"]
        failed = rng.choices([None, "not_repaired", "unsafe"], [90, 6, 4])[0]
        if failed:
            note = rng.choice(FAILED_VISITS[failed])
            data.visits.append(
                _visit(fault, start + length * 0.2, start + length * 0.4, failed, note)
            )
        data.visits.append(
            _visit(fault, start + length * 0.5, start + length * 0.9, "repaired", "")
        )


def _add_generation(rng: random.Random, data: Dataset) -> None:
    """Solar panels or generators on the customer side of every seventh transformer or so."""
    for transformer in data.transformers:
        has_any = rng.random() < 0.15
        share = rng.uniform(0.05, 0.4)
        transformer["generation_kw"] = (
            round(transformer["rated_power_kva"] * share) if has_any else 0
        )


def _visit(fault: dict, arrived: datetime, cleared: datetime, outcome: str, note: str) -> dict:
    return {
        "transformer_id": fault["transformer_id"],
        "technician": fault["reported_by"],
        "arrived_at": arrived,
        "cleared_at": cleared,
        "cleared_by": fault["reported_by"],
        "outcome": outcome,
        "note": note,
    }


def load(session: Session, data: Dataset) -> None:
    for model, rows in (
        (District, data.districts),
        (DistrictCustomerCount, data.counts),
        (Transformer, data.transformers),
        (Fault, data.faults),
        (Outage, data.outages),
        (MaintenanceLog, data.maintenance),
        (SiteVisit, data.visits),
    ):
        # The id columns are GENERATED ALWAYS, so explicit ids need an override, and the
        # sequence then has to be moved past them.
        table = model.__table__
        columns = ", ".join(rows[0])
        values = ", ".join(f":{column}" for column in rows[0])
        session.execute(
            text(f"INSERT INTO {table} ({columns}) OVERRIDING SYSTEM VALUE VALUES ({values})"),
            rows,
        )
        if "id" in rows[0]:
            session.execute(
                text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), :last)"),
                {"last": rows[-1]["id"]},
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Load synthetic demo data")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset", action="store_true", help="DELETE all existing rows first")
    args = parser.parse_args()

    data = generate(args.seed)
    with Session(get_engine()) as session, session.begin():
        if args.reset:
            session.execute(
                text(
                    "TRUNCATE site_visits, scada_states, maintenance_logs, outages, faults, "
                    "transformers, "
                    "district_customer_counts, districts RESTART IDENTITY"
                )
            )
        elif session.scalar(select(func.count()).select_from(District)):
            sys.exit("The database is not empty. Use --reset to delete everything and reload.")
        load(session, data)
    print(
        f"{len(data.transformers)} transformers, {len(data.faults)} faults, "
        f"{len(data.outages)} outages, {len(data.maintenance)} maintenance logs, "
        f"{len(data.visits)} site visits, "
        f"{data.skipped} overlapping outages skipped"
    )


if __name__ == "__main__":
    main()
