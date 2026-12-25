"""SCADA is often the first to know. The operator must see it without anybody reporting it."""

from datetime import UTC, datetime, timedelta

from app.core.localtime import local_time
from tests.conftest import KEY
from tests.test_control_room import board, restore, start_outage
from tests.test_field import reading, send


def ago(minutes):
    return (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()


def lost(minutes, **changes):
    return reading(energized=False, breaker="open", measured_at=ago(minutes), **changes)


def test_an_alarm_on_a_quiet_transformer_reaches_the_operator(client, operator):
    send(client, reading(alarm="gas_relay", measured_at=ago(1)))
    row = board(client)[0]
    assert (row["code"], row["stage"]) == ("DEMO-0001", "scada_alarm")
    page = operator.get("/control-room").text
    assert "SCADA alarm</span>" in page and "Gas relay" in page
    # Once a fault is open, the usual stages take over. Without the alarm nothing is left.
    operator.post("/control-room/1/faults", data={"fault_type": "insulation"})
    assert board(client)[0]["stage"] == "waiting"
    operator.post("/control-room/1/faults/1/close", data={"resolution": "x"})
    send(client, reading())
    assert board(client) == []


def test_lost_power_appears_with_the_time_scada_gives(client, operator):
    send(client, reading(measured_at=ago(12)))
    assert board(client) == []
    for minutes in (10, 6, 2):
        send(client, lost(minutes))
    row = board(client)[0]
    assert row["stage"] == "power_lost"
    since = datetime.fromisoformat(row["power_lost_at"])
    assert abs(since - datetime.fromisoformat(ago(10))) < timedelta(seconds=5)
    assert "no outage is recorded" in operator.get("/control-room/1").text

    operator.post("/control-room/1/cut")
    outage = client.get("/api/outages").json()["items"][0]
    assert datetime.fromisoformat(outage["started_at"]) == since
    assert (outage["is_planned"], outage["isolated_by"]) == (False, "Olcay")
    row = board(client)[0]
    assert (row["stage"], row["power_lost_at"]) == ("waiting", None)


def test_a_crew_at_a_transformer_that_lost_its_power(crew, operator):
    """The walk-through in the README."""
    client, url = crew
    send(client, lost(3))
    client.post(f"{url}/arrive")
    client.post(f"{url}/ask-power-off")
    row = board(client)[0]
    assert row["stage"] == "power_off_requested" and row["power_lost_at"] is not None
    assert "Record the outage and lock" in operator.get("/control-room/1").text
    operator.post("/control-room/1/cut")
    steps = {"tested": "yes", "earthed": "yes", "covered": "yes"}
    assert client.post(f"{url}/earthed", data=steps).status_code == 200
    done = {"outcome": "repaired", "everyone_clear": "yes"}
    assert client.post(f"{url}/clear", data=done).status_code == 200
    assert "Power is back" in operator.post("/control-room/1/restore/1").text
    assert board(client) == []


def test_returning_power_is_not_reported_as_a_new_loss(client, operator):
    """The last reading is still from the outage that the operator has just ended."""
    send(client, lost(1))
    operator.post("/control-room/1/cut")
    assert restore(client, 1).status_code == 200
    assert board(client) == []


def test_power_that_never_returned_starts_a_new_outage(client, operator):
    send(client, lost(10))
    operator.post("/control-room/1/cut")
    restore(client, 1)
    back = client.get("/api/outages").json()["items"][0]["restored_at"]
    later = (datetime.fromisoformat(back) + timedelta(seconds=1)).isoformat()
    send(client, reading(energized=False, breaker="open", measured_at=later))
    row = board(client)[0]
    assert (row["stage"], row["power_lost_at"]) == ("power_lost", back)
    # The two outages touch but do not overlap, so the database accepts the second one.
    assert operator.post("/control-room/1/cut").status_code == 200
    assert client.get("/api/outages").json()["total"] == 2


def test_an_old_loss_is_not_blamed_on_a_fault_reported_days_later(client, operator):
    send(client, lost(60 * 24 * 3))
    fault = {"transformer_id": 1, "fault_type": "other", "reported_by": "x"}
    client.post("/api/faults", json=fault, headers=KEY)
    assert operator.post("/control-room/1/cut").status_code == 200
    outage = client.get("/api/outages").json()["items"][0]
    assert (outage["fault_id"], outage["is_planned"]) == (None, False)


def test_a_recorded_outage_is_no_unrecorded_loss(client, grid):
    start_outage(client)
    send(client, lost(1))
    row = board(client)[0]
    assert (row["stage"], row["power_lost_at"]) == ("waiting", None)


def test_transformers_out_of_service_stay_quiet(client, grid):
    send(client, lost(1, transformer_id=3, alarm="overload"))
    assert board(client) == []


def test_since_when_survives_repeated_and_late_readings(crew):
    client, url = crew
    changed = datetime.fromisoformat(ago(20))
    send(client, reading(measured_at=ago(30)))
    send(client, reading(energized=False, breaker="open", measured_at=changed.isoformat()))
    send(client, lost(5))
    send(client, reading(measured_at=ago(25)))  # arrives late, belongs to the time before
    assert datetime.fromisoformat(board(client)[0]["power_lost_at"]) == changed
    send(client, reading(measured_at=ago(4)))
    assert "Since" not in client.get(url).text  # nobody knows how long it had been energized
    again = ago(3)
    send(client, reading(energized=False, breaker="open", measured_at=again))
    send(client, lost(0))
    assert f"Since {local_time(datetime.fromisoformat(again))}." in client.get(url).text


def test_find_a_transformer_by_its_code(operator):
    for code in ("DEMO-0002", " demo-0002 "):
        answer = operator.get("/control-room", params={"find": code}, follow_redirects=False)
        assert answer.headers["location"] == "/control-room/2"
    for code in ("DEMO-9999", "\x00", "<script>alert(1)</script>"):
        missing = operator.get("/control-room", params={"find": code})
        assert missing.status_code == 404
        assert "There is no transformer with this code." in missing.text
        assert "<script>alert" not in missing.text


def test_the_operator_opens_a_fault(operator):
    path = "/control-room/2/faults"
    wrong = operator.post(path, data={"description": "Customer called"})
    assert wrong.status_code == 422
    assert "Choose a fault type." in wrong.text and "Customer called</textarea>" in wrong.text
    form = {"fault_type": "oil_leak", "description": "Customer called"}
    assert "Fault opened." in operator.post(path, data=form).text
    fault = operator.get("/api/faults").json()["items"][0]
    assert (fault["transformer_id"], fault["reported_by"]) == (2, "Olcay")
    assert operator.post(path, data=form).status_code == 409
