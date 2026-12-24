import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import api
from tests.conftest import KEY

FAULT = {"transformer_id": 1, "fault_type": "oil_leak", "reported_by": "tech-1"}
CLOSE = {"closed_by": "tech-2", "resolution": "gasket replaced"}


def open_fault(client, **changes):
    return client.post("/api/faults", json=FAULT | changes, headers=KEY)


def test_open_list_close(client, grid):
    created = open_fault(client)
    assert created.status_code == 201
    assert created.json()["closed_at"] is None
    assert client.get("/api/faults", params={"status": "open"}).json()["total"] == 1

    closed = client.post("/api/faults/1/close", json=CLOSE, headers=KEY)
    assert closed.status_code == 200
    assert closed.json()["closed_by"] == "tech-2"
    assert client.get("/api/faults", params={"status": "open"}).json()["total"] == 0
    assert client.get("/api/faults", params={"status": "closed"}).json()["total"] == 1


def test_writes_need_the_right_key(client, grid):
    for headers in ({}, {"X-API-Key": "wrong"}, {"X-API-Key": "yanlış".encode()}):
        assert client.post("/api/faults", json=FAULT, headers=headers).status_code == 401
        assert client.post("/api/faults/1/close", json=CLOSE, headers=headers).status_code == 401
    assert client.get("/api/faults").json()["total"] == 0


def test_second_open_fault_of_same_type_conflicts(client, grid):
    assert open_fault(client).status_code == 201
    assert open_fault(client).status_code == 409
    assert open_fault(client, fault_type="fuse_blown").status_code == 201
    client.post("/api/faults/1/close", json=CLOSE, headers=KEY)
    assert open_fault(client).status_code == 201  # allowed again once closed


def test_bad_input(client, grid):
    assert open_fault(client, transformer_id=99).status_code == 404
    assert open_fault(client, transformer_id=3).status_code == 409  # out of service
    assert open_fault(client, fault_type="ghost").status_code == 422
    assert open_fault(client, reported_by="   ").status_code == 422
    assert open_fault(client, opened_at="2026-01-01T10:00:00").status_code == 422  # no time zone
    assert open_fault(client, opened_at="2099-01-01T10:00:00Z").status_code == 422
    assert client.post("/api/faults/99/close", json=CLOSE, headers=KEY).status_code == 404


def test_only_one_of_ten_simultaneous_closes_wins(client, grid):
    open_fault(client)
    barrier = threading.Barrier(10)

    def close(number: int) -> tuple[int, str]:
        own_client = TestClient(api)
        barrier.wait()
        body = {"closed_by": f"tech-{number}", "resolution": "done"}
        response = own_client.post("/api/faults/1/close", json=body, headers=KEY)
        return response.status_code, body["closed_by"]

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(close, range(10)))

    assert sorted(code for code, _ in results) == [200] + [409] * 9
    winner = next(name for code, name in results if code == 200)
    assert client.get("/api/faults").json()["items"][0]["closed_by"] == winner
