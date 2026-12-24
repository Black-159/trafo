"""Input that used to reach PostgreSQL and come back as a 500."""

import pytest

from app.core.throttle import FailureThrottle
from tests.conftest import KEY

HUGE = 10**20
FAULT = {"transformer_id": 1, "fault_type": "other", "reported_by": "x"}
OUTAGE = {
    "transformer_id": 1,
    "is_planned": False,
    "affected_customers": 5,
    "started_at": "2026-03-01T10:00:00Z",
    "restored_at": "2026-03-01T11:00:00Z",
}


@pytest.mark.parametrize("bad_id", [HUGE, 0, -1])
def test_ids_out_of_range(client, bad_id):
    for path in (
        f"/api/transformers/{bad_id}",
        f"/api/transformers/{bad_id}/history",
        f"/api/transformers?district_id={bad_id}",
        f"/api/faults?transformer_id={bad_id}",
        f"/api/outages?transformer_id={bad_id}",
        f"/api/maintenance?transformer_id={bad_id}",
        f"/api/reports/reliability?district_id={bad_id}&from=2026-01&to=2026-01",
    ):
        assert client.get(path).status_code == 422, path
    qr = client.get(f"/api/transformers/{bad_id}/qr.svg", headers=KEY)
    close = client.post(
        f"/api/faults/{bad_id}/close", json={"closed_by": "a", "resolution": "b"}, headers=KEY
    )
    restore = client.post(f"/api/outages/{bad_id}/restore", json={}, headers=KEY)
    assert {qr.status_code, close.status_code, restore.status_code} == {422}
    for url, body in (("faults", FAULT), ("outages", OUTAGE)):
        response = client.post(f"/api/{url}", json=body | {"transformer_id": bad_id}, headers=KEY)
        assert response.status_code == 422
    linked = client.post("/api/outages", json=OUTAGE | {"fault_id": bad_id}, headers=KEY)
    assert linked.status_code == 422


def test_text_postgres_cannot_store(client, grid):
    for field in ("description", "reported_by"):
        body = FAULT | {field: "a\x00b"}
        assert client.post("/api/faults", json=body, headers=KEY).status_code == 422
    raw = '{"transformer_id":1,"fault_type":"other","reported_by":"\\ud800"}'
    headers = KEY | {"Content-Type": "application/json"}
    assert client.post("/api/faults", content=raw, headers=headers).status_code == 422
    form = {"access_code": "field-1234", "fault_type": "other", "reported_by": "a\x00b"}
    assert client.post(f"/t/{grid[0].qr_token}/faults", data=form).status_code == 422


def test_absurdly_old_date(client, grid):
    body = FAULT | {"opened_at": "0001-01-01T00:00:00+14:00"}
    assert client.post("/api/faults", json=body, headers=KEY).status_code == 422


def test_outage_time_must_fit_its_fault(client, grid):
    client.post("/api/faults", json=FAULT | {"opened_at": "2026-03-10T12:00:00Z"}, headers=KEY)

    def post(start: str, end: str) -> int:
        body = OUTAGE | {"fault_id": 1, "started_at": start, "restored_at": end}
        return client.post("/api/outages", json=body, headers=KEY).status_code

    assert post("2026-02-10T12:00:00Z", "2026-02-10T13:00:00Z") == 422
    # Power went out two hours before anyone reported the fault: normal.
    assert post("2026-03-10T10:00:00Z", "2026-03-10T11:00:00Z") == 201


def test_outage_cannot_start_after_its_fault_closed(client, metrics_fixture):
    body = OUTAGE | {
        "fault_id": 1,
        "started_at": "2026-04-05T10:00:00Z",
        "restored_at": "2026-04-05T11:00:00Z",
    }
    assert client.post("/api/outages", json=body, headers=KEY).status_code == 422


def test_new_lists(client, metrics_fixture):
    assert [d["name"] for d in client.get("/api/districts").json()] == ["Alfa", "Beta"]
    assert client.get("/api/outages").json()["total"] == 7
    assert client.get("/api/outages", params={"ongoing": True}).json()["total"] == 1
    assert client.get("/api/outages", params={"ongoing": False}).json()["total"] == 6
    one = client.get("/api/outages", params={"transformer_id": 3}).json()
    assert [o["transformer_id"] for o in one["items"]] == [3]
    log = {"transformer_id": 1, "kind": "cleaning", "performed_by": "x"}
    client.post("/api/maintenance", json=log, headers=KEY)
    assert client.get("/api/maintenance", params={"transformer_id": 1}).json()["total"] == 1
    assert client.get("/api/maintenance", params={"transformer_id": 2}).json()["total"] == 0


def test_access_code_guessing_is_stopped(client, grid):
    url = f"/t/{grid[0].qr_token}/faults"
    form = {"fault_type": "other", "reported_by": "x"}
    codes = [client.post(url, data=form | {"access_code": f"{i}"}).status_code for i in range(12)]
    assert codes == [401] * 10 + [429] * 2
    # Even the right code has to wait, otherwise guessing could go on.
    assert client.post(url, data=form | {"access_code": "field-1234"}).status_code == 429
    assert client.get(f"/t/{grid[0].qr_token}").status_code == 200
    assert client.get("/api/faults").json()["total"] == 0


def test_throttle_window_and_reset():
    now = [0.0]
    throttle = FailureThrottle(limit=2, window_seconds=60, clock=lambda: now[0])
    assert [throttle.start("a") for _ in range(3)] == [True, True, False]
    assert throttle.start("b")
    now[0] = 61
    assert throttle.start("a")
    throttle.succeed("a")
    assert [throttle.start("a") for _ in range(3)] == [True, True, False]
