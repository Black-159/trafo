from collections import Counter
from datetime import UTC, datetime

import pytest

from scripts import seed
from tests.conftest import KEY


@pytest.fixture(scope="module")
def data():
    return seed.generate(42)


def test_same_seed_same_rows(data):
    assert seed.generate(42) == data
    assert seed.generate(43) != data


def test_nothing_lies_in_the_future(data):
    now = datetime.now(UTC)
    assert all(f["opened_at"] < now and (f["closed_at"] or now) <= now for f in data.faults)


def test_some_transformers_have_generation_behind_them(data):
    known = [t for t in data.transformers if t["generation_kw"]]
    assert 20 < len(known) < 80
    assert all(t["generation_kw"] < t["rated_power_kva"] for t in known)


def test_open_records(data):
    assert sum(f["closed_at"] is None for f in data.faults) == 5
    assert sum(o["restored_at"] is None for o in data.outages) == 2


def test_api_agrees_with_an_independent_calculation(client, session, data):
    """SAIDI/SAIFI computed in Python straight from the generated rows, without any SQL."""
    seed.load(session, data)
    session.commit()
    district_of = {t["id"]: t["district_id"] for t in data.transformers}
    for district in data.districts:
        served = sum(
            t["customer_count"] for t in data.transformers if t["district_id"] == district["id"]
        )
        minutes = interruptions = 0
        for o in data.outages:
            local = o["started_at"].astimezone(seed.ISTANBUL)
            if district_of[o["transformer_id"]] != district["id"] or local.year != 2025:
                continue
            seconds = (o["restored_at"] - o["started_at"]).total_seconds()
            if seconds > 180:
                minutes += seconds / 60 * o["affected_customers"]
                interruptions += o["affected_customers"]
        total = client.get(
            "/api/reports/reliability",
            params={"district_id": district["id"], "from": "2025-01", "to": "2025-12"},
        ).json()["total"]
        assert total["saidi_minutes"] == pytest.approx(minutes / served, abs=1e-3)
        assert total["saifi"] == pytest.approx(interruptions / served, abs=1e-5)
        assert total["saidi_minutes"] > 0


def test_worst_report_finds_the_troubled_transformers(client, session, data):
    seed.load(session, data)
    session.commit()
    rows = client.get(
        "/api/reports/worst-transformers", params={"from": "2024-12", "to": "2026-11", "limit": 12}
    ).json()
    counted = Counter(f["transformer_id"] for f in data.faults)
    assert all(row["fault_count"] == counted[row["transformer_id"]] for row in rows)
    assert len({row["transformer_id"] for row in rows} & data.troubled_ids) >= 6


def test_new_rows_can_be_added_after_seeding(client, session, data):
    seed.load(session, data)
    session.commit()
    busy = {f["transformer_id"] for f in data.faults if f["closed_at"] is None}
    free = next(t["id"] for t in data.transformers if t["id"] not in busy)
    body = {"transformer_id": free, "fault_type": "other", "reported_by": "x"}
    response = client.post("/api/faults", json=body, headers=KEY)
    assert response.status_code == 201
    assert response.json()["id"] == len(data.faults) + 1


def test_power_never_returns_while_a_crew_is_on_site(data):
    visits = {}
    for visit in data.visits:
        visits.setdefault(visit["transformer_id"], []).append(visit)
    checked = 0
    for outage in data.outages:
        back = outage["restored_at"]
        for visit in visits.get(outage["transformer_id"], []) if back else []:
            assert not visit["arrived_at"] <= back < visit["cleared_at"]
            checked += 1
    assert checked > 100
    assert {visit["outcome"] for visit in data.visits} == {"repaired", "not_repaired", "unsafe"}
