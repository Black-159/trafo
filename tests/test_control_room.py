"""The loop between the crew at the transformer and the SCADA operator."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import api
from tests.conftest import KEY
from tests.test_field import FAULT, reading, send

REPAIRED = {"outcome": "repaired", "note": "fuse replaced", "everyone_clear": "yes"}


def start_outage(client, minutes_ago=60, transformer_id=1):
    body = {
        "transformer_id": transformer_id,
        "is_planned": False,
        "affected_customers": 100,
        "started_at": (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat(),
    }
    answer = client.post("/api/outages", json=body, headers=KEY)
    assert answer.status_code == 201
    return answer.json()["id"]


def restore(client, outage_id, **body):
    return client.post(f"/api/outages/{outage_id}/restore", json=body, headers=KEY)


def board(client):
    return client.get("/api/control-room", headers=KEY).json()


def phone(name, url):
    client = TestClient(api, base_url="https://testserver")
    client.post(f"{url}/sign-in", data={"name": name, "code": "field-1234"})
    return client


# The loop


def test_the_whole_loop_in_the_browser(crew, operator):
    client, url = crew
    client.post(f"{url}/faults", data=FAULT)
    assert "Power is off" in operator.post("/control-room/1/cut").text
    outage = board(client)[0]["ongoing_outage"]
    assert outage["fault_id"] == 1 and outage["is_planned"] is False

    client.post(f"{url}/arrive")
    page = operator.get("/control-room/1").text
    assert "Blocked until everyone is clear: Ada" in page
    assert "Restore power</button>" not in page
    refused = operator.post(f"/control-room/1/restore/{outage['id']}")
    assert refused.status_code == 409 and "Ada on site" in refused.text

    sent = client.post(f"{url}/clear", data=REPAIRED)
    assert "The SCADA operator closes the fault and restores power." in sent.text
    row = board(client)[0]
    # The signal alone changes nothing: fault and outage wait for the operator.
    assert row["stage"] == "repaired"
    assert len(row["open_faults"]) == 1 and row["ongoing_outage"] is not None

    page = operator.get("/control-room/1").text
    assert 'value="fuse replaced"' in page  # the crew's words, ready to confirm
    operator.post("/control-room/1/faults/1/close", data={"resolution": "fuse replaced"})
    operator.post(f"/control-room/1/restore/{outage['id']}")
    assert board(client) == []
    assert "Nothing needs attention" in operator.get("/control-room").text
    fault = client.get("/api/faults").json()["items"][0]
    record = client.get("/api/outages").json()["items"][0]
    assert (fault["closed_by"], record["restored_by"]) == ("Olcay", "Olcay")


def test_the_most_urgent_transformer_comes_first(crew):
    client, url = crew
    fault = {"transformer_id": 2, "fault_type": "other", "reported_by": "x"}
    client.post("/api/faults", json=fault, headers=KEY)
    client.post(f"{url}/arrive")
    assert [(r["code"], r["stage"]) for r in board(client)] == [
        ("DEMO-0001", "crew_on_site"),
        ("DEMO-0002", "waiting"),
    ]
    send(client, reading())
    assert board(client)[0]["stage"] == "live_with_crew"
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    send(client, reading(transformer_id=2, measured_at=old))
    rows = board(client)
    assert (rows[0]["scada"]["is_stale"], rows[1]["scada"]["is_stale"]) == (False, True)


def test_signals_from_an_earlier_job_are_not_shown(crew):
    client, url = crew
    # Trouble at another transformer started long ago. It must not widen the search here.
    old = {"transformer_id": 2, "fault_type": "other", "reported_by": "x"}
    client.post("/api/faults", json=old | {"opened_at": "2026-01-01T00:00:00Z"}, headers=KEY)
    client.post(f"{url}/arrive")
    client.post(f"{url}/clear", data=REPAIRED)
    assert [row["code"] for row in board(client)] == ["DEMO-0002"]
    client.post(f"{url}/faults", data=FAULT)
    row = board(client)[0]
    assert (row["code"], row["last_signal"], row["stage"]) == ("DEMO-0001", None, "waiting")


def test_operator_pages_handle_quiet_and_unknown_transformers(operator):
    quiet = operator.get("/control-room/2")
    assert quiet.status_code == 200
    assert "Cut power" in quiet.text and "No open faults." in quiet.text
    assert operator.get("/control-room/99").status_code == 404


def test_a_success_message_is_shown_only_once(crew, operator):
    client, url = crew
    assert "Power is off" in operator.post("/control-room/1/cut").text
    assert "Power is off" not in operator.get("/control-room/1").text
    assert "can see that you are on site" in client.post(f"{url}/arrive").text
    assert "can see that you are on site" not in client.get(url).text


def test_the_operator_sees_scada_alarms(client, operator):
    operator.post("/control-room/1/cut")
    send(client, reading(alarm="gas_relay"))
    assert "Gas relay" in operator.get("/control-room").text
    assert "SCADA alarm: gas relay" in operator.get("/control-room/1").text


def test_unsafe_is_never_shown_as_good_news(crew, operator):
    client, url = crew
    client.post(f"{url}/arrive")
    client.post(f"{url}/clear", data=REPAIRED | {"outcome": "unsafe", "note": "loose cover"})
    page = operator.get("/control-room").text
    assert '<span class="stage red">Marked unsafe</span>' in page
    assert '<span class="stage green">' not in page


def test_cutting_power_without_a_fault_is_planned(operator):
    operator.post("/control-room/1/cut")
    outage = operator.get("/api/outages").json()["items"][0]
    assert outage["is_planned"] is True and outage["affected_customers"] == 480
    assert operator.post("/control-room/1/cut").status_code == 409


# Signing in and out at the transformer


def test_everyone_must_be_clear(crew):
    client, url = crew
    outage = start_outage(client)
    colleague = phone("Can", url)
    client.post(f"{url}/arrive")
    colleague.post(f"{url}/arrive")
    client.post(f"{url}/clear", data=REPAIRED)
    refused = restore(client, outage)
    assert refused.status_code == 409
    assert refused.json()["people_on_site"] == ["Can"]


def test_nobody_can_clear_a_colleague_from_the_phone(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    colleague = phone("Can", url)
    assert "Work finished" not in colleague.get(url).text
    assert colleague.post(f"{url}/clear", data=REPAIRED).status_code == 404
    assert len(board(client)[0]["people_on_site"]) == 1


def test_a_second_phone_with_the_same_name(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    second = phone("ADA", url)
    assert "Not you? Change the name" in second.get(url).text
    assert second.post(f"{url}/arrive").status_code == 409


def test_the_signal_must_be_complete(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    for changes, hint in (
        ({"outcome": ""}, "Choose a result."),
        ({"outcome": "fine"}, "Choose a result."),
        ({"everyone_clear": ""}, "Tick the box once everyone is clear."),
        ({"outcome": "unsafe", "note": " "}, "Describe what you saw."),
        ({"outcome": "not_repaired", "note": ""}, "Describe what you saw."),
    ):
        answer = client.post(f"{url}/clear", data=REPAIRED | changes)
        assert answer.status_code == 422
        assert hint in answer.text
    assert len(board(client)[0]["people_on_site"]) == 1


def test_operator_marks_someone_who_forgot(crew, operator):
    client, url = crew
    outage = start_outage(client)
    client.post(f"{url}/arrive")
    form = {"outcome": "repaired", "note": ""}
    assert operator.post("/control-room/1/visits/1/clear", data=form).status_code == 422
    form["note"] = "Called Ada, everyone is out"
    assert "Marked as clear." in operator.post("/control-room/1/visits/1/clear", data=form).text
    signal = board(client)[0]["last_signal"]
    assert (signal["technician"], signal["cleared_by"]) == ("Ada", "Olcay")
    assert operator.post("/control-room/1/visits/1/clear", data=form).status_code == 409
    assert restore(client, outage).status_code == 200


def test_operator_marks_a_visit_through_the_api(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    body = {"operator": "Olcay", "outcome": "repaired", "note": "radio"}
    path = "/api/control-room/visits/1/clear"
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers=KEY).json()["cleared_by"] == "Olcay"
    assert client.post(path, json=body, headers=KEY).status_code == 409
    missing = client.post("/api/control-room/visits/99/clear", json=body, headers=KEY)
    assert missing.status_code == 404


# Restoring power


def test_the_crew_rule_cannot_be_dodged_with_another_time(crew):
    client, url = crew
    outage = start_outage(client)
    client.post(f"{url}/arrive")
    soon = (datetime.now(UTC) + timedelta(minutes=2)).isoformat()
    assert restore(client, outage, restored_at=soon).status_code == 409
    # Recording a finished outage in one step is held to the same rule.
    now = datetime.now(UTC)
    body = {
        "transformer_id": 1,
        "is_planned": False,
        "affected_customers": 1,
        "started_at": (now - timedelta(hours=5)).isoformat(),
        "restored_at": now.isoformat(),
    }
    assert client.post("/api/outages", json=body, headers=KEY).status_code == 409
    # Power that came back before anyone arrived may still be recorded.
    before = (now - timedelta(minutes=30)).isoformat()
    assert restore(client, outage, restored_at=before).status_code == 200


def test_unsafe_must_be_acknowledged(crew, operator):
    client, url = crew
    outage = start_outage(client)
    client.post(f"{url}/arrive")
    unsafe = REPAIRED | {"outcome": "unsafe", "note": "earthing cable damaged"}
    client.post(f"{url}/clear", data=unsafe)

    refused = restore(client, outage)
    assert refused.status_code == 409
    assert refused.json()["needs"] == "unsafe_acknowledged"
    assert "earthing cable damaged" in refused.json()["detail"]
    page = operator.post(f"/control-room/1/restore/{outage}")
    assert page.status_code == 409 and "I have checked it and power can return" in page.text
    ticked = {"unsafe_acknowledged": "yes"}
    assert operator.post(f"/control-room/1/restore/{outage}", data=ticked).status_code == 200


def test_a_later_repair_replaces_the_unsafe_signal(crew):
    client, url = crew
    outage = start_outage(client)
    for changes in ({"outcome": "unsafe"}, {}):
        client.post(f"{url}/arrive")
        client.post(f"{url}/clear", data=REPAIRED | changes)
    assert restore(client, outage).status_code == 200


def test_a_remaining_problem_always_has_an_open_fault(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    client.post(f"{url}/clear", data=REPAIRED | {"outcome": "unsafe", "note": "loose cover"})
    row = board(client)[0]
    assert row["stage"] == "left_unsafe"
    fault = row["open_faults"][0]
    assert (fault["fault_type"], fault["description"]) == ("other", "loose cover")
    assert row["last_signal"]["outcome"] == "unsafe"

    # With a fault already open, no second one is made.
    client.post(f"{url}/arrive")
    client.post(f"{url}/clear", data=REPAIRED | {"outcome": "not_repaired"})
    assert client.get("/api/faults").json()["total"] == 1
    assert board(client)[0]["stage"] == "not_repaired"


def test_crews_stay_out_of_the_public_api(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    assert client.get("/api/control-room").status_code == 401
    for path in ("/api/transformers/1/history", "/api/transformers", "/api/outages"):
        assert "Ada" not in client.get(path).text


# Two people at the same moment


def test_arriving_and_restoring_at_the_same_moment(crew):
    """Whichever wins, power is never recorded as back while somebody was on site."""
    client, url = crew
    for number in range(12):
        outage = start_outage(client, minutes_ago=0)
        technician = phone(f"tech-{number}", url)
        barrier = threading.Barrier(2)

        def arrive(technician=technician, barrier=barrier):
            barrier.wait()
            return technician.post(f"{url}/arrive", follow_redirects=False).status_code

        def bring_back(outage=outage, barrier=barrier):
            own = TestClient(api)
            barrier.wait()
            return restore(own, outage).status_code

        with ThreadPoolExecutor(2) as pool:
            arrived, restored = pool.submit(arrive), pool.submit(bring_back)
            assert arrived.result() == 303
            answer = restored.result()

        visit = board(client)[0]["people_on_site"][0]
        record = client.get("/api/outages", params={"transformer_id": 1}).json()["items"][0]
        if answer == 200:
            back = datetime.fromisoformat(record["restored_at"])
            assert back <= datetime.fromisoformat(visit["arrived_at"])
        else:
            assert answer == 409 and record["restored_at"] is None
        technician.post(f"{url}/clear", data=REPAIRED)
        if answer == 409:
            assert restore(client, outage).status_code == 200


def test_only_one_of_many_restores_wins(client, grid):
    outage = start_outage(client)
    barrier = threading.Barrier(6)

    def bring_back(number):
        own = TestClient(api)
        barrier.wait()
        return restore(own, outage, restored_by=f"op-{number}").status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(bring_back, range(6))) == [200] + [409] * 5
