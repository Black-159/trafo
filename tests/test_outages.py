from tests.conftest import KEY

OUTAGE = {
    "transformer_id": 1,
    "is_planned": False,
    "affected_customers": 100,
    "started_at": "2026-03-01T10:00:00+03:00",
    "restored_at": "2026-03-01T11:00:00+03:00",
}


def post(client, **changes):
    return client.post("/api/outages", json=OUTAGE | changes, headers=KEY)


def restore(client, outage_id, when=None):
    body = {"restored_at": when} if when else {}
    return client.post(f"/api/outages/{outage_id}/restore", json=body, headers=KEY)


def test_overlap_conflicts_but_touching_does_not(client, grid):
    assert post(client).status_code == 201
    late = "2026-03-01T12:00:00+03:00"
    assert post(client, started_at="2026-03-01T10:59:00+03:00", restored_at=late).status_code == 409
    assert post(client, started_at="2026-03-01T11:00:00+03:00", restored_at=late).status_code == 201
    assert post(client, transformer_id=2).status_code == 201


def test_ongoing_outage_blocks_later_ones_until_restored(client, grid):
    assert post(client, restored_at=None).status_code == 201
    later = {"started_at": "2026-03-05T10:00:00Z", "restored_at": "2026-03-05T11:00:00Z"}
    assert post(client, **later).status_code == 409
    assert restore(client, 1, "2026-02-28T00:00:00Z").status_code == 422
    assert restore(client, 1, "2026-03-01T09:00:00Z").status_code == 200
    assert restore(client, 1).status_code == 409
    assert restore(client, 99).status_code == 404
    assert post(client, **later).status_code == 201


def test_fault_link_rules(client, grid):
    fault = {"transformer_id": 1, "fault_type": "other", "reported_by": "x"}
    opened = {"opened_at": OUTAGE["started_at"]}
    client.post("/api/faults", json=fault | opened, headers=KEY)
    assert post(client, fault_id=1, is_planned=True).status_code == 422
    assert post(client, fault_id=1, transformer_id=2).status_code == 409
    assert post(client, fault_id=99).status_code == 404
    assert post(client, fault_id=1).status_code == 201


def test_bad_input(client, grid):
    assert post(client, affected_customers=481).status_code == 422
    assert post(client, affected_customers=0).status_code == 422
    assert post(client, restored_at=OUTAGE["started_at"]).status_code == 422
    assert post(client, transformer_id=99).status_code == 404
    assert client.post("/api/outages", json=OUTAGE).status_code == 401


def test_history_is_newest_first_and_limited(client, grid):
    log = {
        "transformer_id": 1,
        "kind": "oil_test",
        "performed_by": "x",
        "performed_at": "2026-01-01T00:00:00Z",
    }
    fault = {"transformer_id": 1, "fault_type": "other", "reported_by": "x"}
    client.post("/api/maintenance", json=log, headers=KEY)
    client.post("/api/faults", json=fault | {"opened_at": "2026-05-01T00:00:00Z"}, headers=KEY)
    post(client)
    events = client.get("/api/transformers/1/history").json()
    assert [e["type"] for e in events] == ["fault", "outage", "maintenance"]
    assert len(client.get("/api/transformers/1/history", params={"limit": 1}).json()) == 1


def test_maintenance_errors(client, grid):
    log = {"transformer_id": 99, "kind": "oil_test", "performed_by": "x"}
    assert client.post("/api/maintenance", json=log).status_code == 401
    assert client.post("/api/maintenance", json=log, headers=KEY).status_code == 404
