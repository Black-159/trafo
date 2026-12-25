"""Before anybody touches the equipment: ask, switch off, lock, test, earth."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import api
from tests.conftest import KEY
from tests.test_control_room import REPAIRED, board, phone, restore, start_outage
from tests.test_field import reading, send

STEPS = {"tested": "yes", "earthed": "yes", "covered": "yes"}
NO_POWER = {"energized": False, "breaker": "open"}


@pytest.fixture
def locked(crew, operator):
    """Ada is on site and asked for power off. Olcay switched it off and locked it."""
    client, url = crew
    client.post(f"{url}/arrive")
    client.post(f"{url}/ask-power-off")
    operator.post("/control-room/1/cut")
    return client, url


def outage_of(client):
    return client.get("/api/outages").json()["items"][0]


def test_the_start_of_a_job_in_the_browser(crew, operator):
    client, url = crew
    send(client, reading())
    client.post(f"{url}/arrive")
    page = client.get(url).text
    assert page.count("Not confirmed by the operator") == 2
    assert "Tell the operator: tested and earthed" not in page

    assert "can see your request" in client.post(f"{url}/ask-power-off").text
    page = client.get(url).text
    assert "Waiting for the operator. Treat the transformer as live." in page
    assert "Ask the operator to switch off" not in page
    assert board(client)[0]["stage"] == "power_off_requested"
    assert "Crew asks for power off" in operator.get("/control-room").text
    assert "Switch it off and lock it. Asked by Ada." in operator.get("/control-room/1").text

    assert "Power is off and locked" in operator.post("/control-room/1/cut").text
    assert outage_of(client)["isolated_by"] == "Olcay"
    page = client.get(url).text
    assert "Olcay, " in page and "SCADA has not confirmed it yet." in page

    send(client, reading(**NO_POWER))
    assert "SCADA shows no power.</small>" in client.get(url).text.replace("\n", "")

    assert "tested and earthed" in client.post(f"{url}/earthed", data=STEPS).text
    page = client.get(url).text
    assert "Earthed and short-circuited" in page
    assert "Tell the operator: tested and earthed" not in page
    row = board(client)[0]
    assert row["stage"] == "crew_on_site"
    assert row["people_on_site"][0]["earthed_at"] is not None
    assert "tested and earthed" in operator.get("/control-room").text
    assert "tested and earthed" in operator.get("/control-room/1").text


def test_asking_needs_somebody_on_site_and_is_remembered_once(crew):
    client, url = crew
    assert client.post(f"{url}/ask-power-off").status_code == 404
    client.post(f"{url}/arrive")
    client.post(f"{url}/ask-power-off")
    first = board(client)[0]["people_on_site"][0]["power_off_requested_at"]
    assert client.post(f"{url}/ask-power-off").status_code == 200
    assert board(client)[0]["people_on_site"][0]["power_off_requested_at"] == first


def test_nothing_is_left_to_ask_once_it_is_locked(locked):
    client, url = locked
    again = client.post(f"{url}/ask-power-off")
    assert again.status_code == 409 and "Olcay has already switched it off" in again.text


def test_an_outage_alone_is_not_a_lock(crew, operator):
    """Power that went by itself can come back by itself."""
    client, url = crew
    outage = start_outage(client)
    client.post(f"{url}/arrive")
    assert "Not confirmed by the operator" in client.get(url).text
    refused = client.post(f"{url}/earthed", data=STEPS)
    assert refused.status_code == 409 and "has not confirmed yet" in refused.text

    assert "Not locked." in operator.get("/control-room/1").text
    assert "The crew can see" in operator.post(f"/control-room/1/lock/{outage}").text
    assert client.post(f"{url}/earthed", data=STEPS).status_code == 200


def test_every_step_needs_its_own_tick(locked):
    client, url = locked
    for step in STEPS:
        answer = client.post(f"{url}/earthed", data=STEPS | {step: ""})
        assert answer.status_code == 422
        assert "Tick every step" in answer.text
    assert board(client)[0]["people_on_site"][0]["earthed_at"] is None


def test_scada_showing_power_after_the_lock_stops_everybody(locked, operator):
    client, url = locked
    send(client, reading())
    page = client.get(url).text
    assert "SCADA still shows power. Keep clear." in page
    assert "although it was switched off and locked" in page
    assert "Tell the operator: tested and earthed" not in page
    refused = client.post(f"{url}/earthed", data=STEPS)
    assert refused.status_code == 409 and "Keep clear and call the operator" in refused.text
    assert board(client)[0]["stage"] == "live_although_locked"
    assert "Call the crew now." in operator.get("/control-room/1").text


def test_power_coming_back_on_a_working_crew_is_the_first_row(locked):
    client, url = locked
    client.post(f"{url}/earthed", data=STEPS)
    assert board(client)[0]["stage"] == "crew_on_site"
    fault = {"transformer_id": 2, "fault_type": "other", "reported_by": "x"}
    client.post("/api/faults", json=fault, headers=KEY)
    send(client, reading())
    rows = board(client)
    assert [row["stage"] for row in rows] == ["live_although_locked", "waiting"]


def test_a_reading_from_before_the_lock_says_nothing_about_it(crew, operator):
    client, url = crew
    client.post(f"{url}/arrive")
    send(client, reading())
    operator.post("/control-room/1/cut")
    # Until SCADA has measured again, the operator keeps the warning.
    assert board(client)[0]["stage"] == "live_with_crew"
    assert "SCADA has not confirmed it yet." in client.get(url).text
    # A test for voltage at the transformer is worth more than an older reading.
    assert client.post(f"{url}/earthed", data=STEPS).status_code == 200
    assert board(client)[0]["stage"] == "crew_on_site"


def test_the_operator_cannot_confirm_a_lock_against_scada(client, grid):
    outage = start_outage(client)
    send(client, reading())
    path, body = f"/api/outages/{outage}/isolate", {"isolated_by": "Olcay"}
    assert client.post(path, json=body).status_code == 401
    refused = client.post(path, json=body, headers=KEY)
    assert refused.status_code == 409 and "SCADA still shows power" in refused.json()["detail"]
    later = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    send(client, reading(measured_at=later, **NO_POWER))
    assert client.post(path, json=body, headers=KEY).json()["isolated_by"] == "Olcay"
    assert client.post(path, json=body, headers=KEY).status_code == 409
    assert client.post("/api/outages/99/isolate", json=body, headers=KEY).status_code == 404


def test_an_old_reading_neither_confirms_nor_forbids(crew, operator, session):
    """When the link to SCADA is down, the operator and the crew can still go on."""
    client, url = crew
    outage = start_outage(client, minutes_ago=60)
    client.post(f"{url}/arrive")
    ten_minutes_ago = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    send(client, reading(measured_at=ten_minutes_ago))
    assert operator.post(f"/control-room/1/lock/{outage}").status_code == 200

    # The same with a lock that is older than the last reading.
    session.execute(text("UPDATE outages SET isolated_at = now() - interval '20 minutes'"))
    session.commit()
    assert board(client)[0]["stage"] == "live_although_locked"  # last known live stays a warning
    assert client.post(f"{url}/earthed", data=STEPS).status_code == 200

    nine_minutes_ago = (datetime.now(UTC) - timedelta(minutes=9)).isoformat()
    send(client, reading(measured_at=nine_minutes_ago, **NO_POWER))
    page = client.get(url).text
    assert "SCADA has not confirmed it yet." in page
    assert "SCADA shows no power" not in page


def test_reporting_the_earthing_twice_keeps_the_first_time(locked):
    client, url = locked
    client.post(f"{url}/earthed", data=STEPS)
    first = board(client)[0]["people_on_site"][0]["earthed_at"]
    assert client.post(f"{url}/earthed", data=STEPS).status_code == 200
    assert board(client)[0]["people_on_site"][0]["earthed_at"] == first


def test_only_one_operator_locks(client, grid):
    outage = start_outage(client)
    barrier = threading.Barrier(6)

    def lock(number):
        own = TestClient(api)
        barrier.wait()
        body = {"isolated_by": f"op-{number}"}
        return own.post(f"/api/outages/{outage}/isolate", json=body, headers=KEY).status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(lock, range(6))) == [200] + [409] * 5


def test_who_leaves_takes_the_earthing_away(locked):
    """The next one on site has to test and earth again."""
    client, url = locked
    colleague = phone("Can", url)
    colleague.post(f"{url}/arrive")
    client.post(f"{url}/earthed", data=STEPS)
    assert "Earthed and short-circuited" in colleague.get(url).text
    client.post(f"{url}/clear", data=REPAIRED)
    page = colleague.get(url).text
    assert "Earthed and short-circuited" not in page
    assert "Tell the operator: tested and earthed" in page


def test_the_operator_must_ask_about_the_earthing(locked, operator):
    client, url = locked
    client.post(f"{url}/earthed", data=STEPS)
    assert "Ada earthed this transformer." in operator.get("/control-room/1").text
    form = {"outcome": "repaired", "note": "Called Ada, everyone is out"}
    refused = operator.post("/control-room/1/visits/1/clear", data=form)
    assert refused.status_code == 409 and "Confirm that the earthing is removed" in refused.text
    body = form | {"operator": "Olcay"}
    answer = client.post("/api/control-room/visits/1/clear", json=body, headers=KEY)
    assert answer.json()["needs"] == "earthing_removed"
    ticked = form | {"earthing_removed": "yes"}
    assert operator.post("/control-room/1/visits/1/clear", data=ticked).status_code == 200
    # Too late: the question about the earthing must not hide that she is clear already.
    assert "Ada is already clear" in operator.post("/control-room/1/visits/1/clear", data=form).text


def test_a_lock_cannot_be_ended_behind_the_crews_back(crew, operator):
    """An earlier time for the return of power would otherwise get past the crew rule."""
    client, url = crew
    operator.post("/control-room/1/cut")
    outage = outage_of(client)
    before_arrival = datetime.now(UTC).isoformat()
    client.post(f"{url}/arrive")
    refused = restore(client, outage["id"], restored_at=before_arrival)
    assert refused.status_code == 409 and refused.json()["people_on_site"] == ["Ada"]
    client.post(f"{url}/clear", data=REPAIRED)
    assert restore(client, outage["id"], restored_at=before_arrival).status_code == 200


def test_power_cannot_be_recorded_as_back_before_the_lock(client, grid):
    outage = start_outage(client, minutes_ago=60)
    body = {"isolated_by": "Olcay"}
    assert client.post(f"/api/outages/{outage}/isolate", json=body, headers=KEY).status_code == 200
    earlier = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
    assert restore(client, outage, restored_at=earlier).status_code == 422
    assert restore(client, outage).status_code == 200


def test_somebody_alone_is_told_so(locked):
    client, url = locked
    assert "Nobody works alone" in client.get(url).text
    colleague = phone("Can", url)
    colleague.post(f"{url}/arrive")
    assert "Nobody works alone" not in client.get(url).text


def test_the_page_updates_itself(crew, operator):
    client, url = crew
    client.post(f"{url}/arrive")
    for address, page in (
        (url, client.get(url).text),
        # An error is shown at the address of the form, which cannot be fetched again.
        (url, client.post(f"{url}/clear", data={}).text),
        ("/control-room", operator.get("/control-room").text),
        ("/control-room/1", operator.get("/control-room/1").text),
    ):
        assert f'data-url="{address}"' in page
        assert "data-live" in page
    script = page.split('<script src="')[1].split('"')[0]
    answer = client.get(script)
    assert answer.status_code == 200 and "data-live" in answer.text


def test_known_generation_is_pointed_out(crew, operator, session, grid):
    client, url = crew
    assert "solar panels or generators" not in client.get(url).text
    session.merge(grid[0]).generation_kw = 85
    session.commit()
    assert "85 kW of solar panels or generators" in client.get(url).text
    assert "85 kW of solar panels or generators" in operator.get("/control-room/1").text
