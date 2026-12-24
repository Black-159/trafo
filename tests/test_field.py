from datetime import UTC, datetime, timedelta

from tests.conftest import KEY

FAULT = {"fault_type": "oil_leak", "description": "leak"}


def reading(**changes):
    return {
        "transformer_id": 1,
        "energized": True,
        "breaker": "closed",
        "measured_at": datetime.now(UTC).isoformat(),
    } | changes


def send(client, *readings):
    return client.post("/api/scada/readings", json=list(readings), headers=KEY)


# Reporting


def test_report_and_reload(crew):
    client, url = crew
    assert "No open faults" in client.get(url).text
    posted = client.post(f"{url}/faults", data=FAULT, follow_redirects=False)
    assert posted.status_code == 303
    page = client.get(posted.headers["location"]).text
    assert "Fault reported." in page
    assert "This fault is open now" in page
    assert client.get("/api/faults").json()["items"][0]["reported_by"] == "Ada"


def test_errors_say_what_to_do_and_keep_the_text(crew):
    client, url = crew
    page = client.post(f"{url}/faults", data={"description": "long story"})
    assert page.status_code == 422
    assert "Choose a fault type." in page.text
    assert "long story" in page.text
    client.post(f"{url}/faults", data=FAULT)
    again = client.post(f"{url}/faults", data=FAULT)
    assert again.status_code == 409
    assert "already exists" in again.text


def test_html_is_escaped_everywhere(client, grid, operator):
    script = "<script>alert(1)</script>"
    url = f"/t/{grid[0].qr_token}"
    client.post(f"{url}/sign-in", data={"name": script, "code": "field-1234"})
    client.post(f"{url}/faults", data=FAULT | {"description": script})
    client.post(f"{url}/arrive")
    before = [client.get(url).text, operator.get("/control-room").text]
    clear = {"outcome": "unsafe", "note": script, "everyone_clear": "yes"}
    client.post(f"{url}/clear", data=clear)
    after = [client.get(url).text, operator.get("/control-room/1").text]
    for page in before + after:
        assert "<script>alert" not in page
        assert "&lt;script&gt;alert" in page


def test_no_choice_is_made_for_the_technician(crew):
    client, url = crew
    client.post(f"{url}/arrive")
    page = client.get(url).text
    assert page.count('<option value="">Choose</option>') == 2
    assert "selected" not in page


# SCADA status


def test_scada_status_and_age(crew):
    client, url = crew
    assert "No SCADA data. Treat the transformer as live." in client.get(url).text

    send(client, reading(oil_temperature_c=61.5))
    page = client.get(url).text
    assert ">Energized<" in page and "61.5 °C" in page
    assert 'data-limit="300"' in page  # lets the open page notice when the reading gets old

    later = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    send(client, reading(energized=False, breaker="open", measured_at=later))
    assert "SCADA shows no power" in client.get(url).text


def test_old_scada_data_never_reads_as_current(crew):
    client, url = crew
    old = datetime.now(UTC) - timedelta(minutes=6)
    send(client, reading(energized=False, breaker="open", measured_at=old.isoformat()))
    page = client.get(url).text
    assert "SCADA data is old. Treat the transformer as live." in page
    assert "SCADA shows no power" not in page


def test_page_never_calls_the_equipment_safe(crew):
    client, url = crew
    send(client, reading(energized=False, breaker="open"))
    page = client.get(url).text.lower()
    assert "never proves that the equipment is dead" in page
    for claim in ("is safe", "safe to", "you can work", "no danger", "is dead now"):
        assert claim not in page


def test_late_reading_does_not_replace_a_newer_one(client, grid):
    now = datetime.now(UTC)
    old = (now - timedelta(minutes=2)).isoformat()
    assert send(client, reading(measured_at=now.isoformat())).json()["updated"] == 1
    assert send(client, reading(energized=False, measured_at=old)).json()["updated"] == 0
    both = send(
        client,
        reading(transformer_id=2, energized=False, measured_at=now.isoformat()),
        reading(transformer_id=2, energized=True, measured_at=old),
    )
    assert both.json() == {"received": 2, "updated": 1}


def test_a_fast_clock_does_not_keep_a_reading_fresh(client, grid, operator):
    ahead = datetime.now(UTC) + timedelta(minutes=4)
    send(client, reading(measured_at=ahead.isoformat()))
    client.post("/api/outages", headers=KEY, json={
        "transformer_id": 1, "is_planned": True, "affected_customers": 1,
        "started_at": "2026-03-01T10:00:00Z",
    })  # fmt: skip
    scada = client.get("/api/control-room", headers=KEY).json()[0]["scada"]
    assert datetime.fromisoformat(scada["measured_at"]) <= datetime.now(UTC)


def test_bad_readings(client, grid):
    assert client.post("/api/scada/readings", json=[reading()]).status_code == 401
    assert send(client).status_code == 422
    assert send(client, reading(breaker="maybe")).status_code == 422
    assert send(client, reading(oil_temperature_c=9999)).status_code == 422
    assert send(client, reading(), reading(transformer_id=99)).status_code == 404


# History


def test_history_is_sorted_and_leaves_out_empty_visits(crew):
    client, url = crew
    for kind, day in (("cleaning", "2026-01-05"), ("oil_test", "2026-05-05")):
        body = {"transformer_id": 1, "kind": kind, "performed_by": "x"}
        client.post(
            "/api/maintenance", json=body | {"performed_at": f"{day}T10:00:00Z"}, headers=KEY
        )
    body = {"transformer_id": 1, "fault_type": "fuse_blown", "reported_by": "x"}
    opened = client.post(
        "/api/faults", json=body | {"opened_at": "2026-03-05T10:00:00Z"}, headers=KEY
    ).json()
    close = {"closed_by": "x", "resolution": "fuse replaced"}
    client.post(f"/api/faults/{opened['id']}/close", json=close, headers=KEY)
    client.post(f"{url}/arrive")
    client.post(f"{url}/clear", data={"outcome": "repaired", "everyone_clear": "yes"})

    page = client.get(url).text
    order = [page.index(text) for text in ("fuse replaced", "Oil test", "Cleaning")]
    assert order == sorted(order)
    assert "Ada: Repaired" not in page
