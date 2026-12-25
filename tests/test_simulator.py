import io
import json
import random
from datetime import UTC, datetime

from app.scada.schemas import Reading
from scripts import simulate_scada
from scripts.simulate_scada import Trips, make_reading

TRANSFORMER = {"id": 7}


def simulate(is_out, alarm=None, hour=12, is_tripped=False):
    now = datetime(2026, 3, 1, hour, tzinfo=UTC)
    reading = make_reading(TRANSFORMER, is_out, alarm, now, random.Random(1), is_tripped)
    return Reading.model_validate(reading)  # the API would accept it


def test_an_outage_means_no_power_and_an_open_breaker():
    reading = simulate(is_out=True, alarm="earth_fault")
    assert (reading.energized, reading.breaker, reading.alarm) == (False, "open", None)
    assert reading.oil_temperature_c < 30


def test_a_live_transformer_is_warm_and_reports_its_alarm():
    assert all(35 < simulate(False, hour=h).oil_temperature_c < 85 for h in range(24))
    hot = simulate(False, alarm="high_temperature")
    assert hot.alarm == "high_temperature"
    assert hot.oil_temperature_c > simulate(False).oil_temperature_c + 30


def test_a_trip_shows_no_power_and_says_why():
    reading = simulate(is_out=False, alarm="high_temperature", is_tripped=True)
    assert (reading.energized, reading.breaker, reading.alarm) == (False, "open", "gas_relay")


def test_a_trip_lasts_until_the_operator_restores_the_power():
    trips = Trips(random.Random(1))
    assert trips.update(out=set(), faulty=set()) == set()  # nothing was seen working yet
    trips.seen = {1, 2, 3}
    assert trips.update(out={1}, faulty={2}) == {3}
    trips.chance = 1.0
    assert trips.update(out={1}, faulty={2}) == {3}  # still unnoticed, so no second one
    trips.chance = 0.0
    assert trips.update(out={3}, faulty=set()) == {3}  # recorded, still without power
    assert trips.update(out=set(), faulty=set()) == set()


def test_a_reading_is_never_newer_than_what_it_is_based_on(monkeypatch):
    """Otherwise it could show power at a moment after the operator had switched it off."""
    asked_at, sent = [], []

    def get_all(path):
        asked_at.append(datetime.now(UTC))
        return [{"id": 1}] if path == "/api/transformers" else []

    def urlopen(request, timeout):
        sent.extend(json.loads(request.data))
        return io.BytesIO()

    monkeypatch.setattr(simulate_scada, "_get_all", get_all)
    monkeypatch.setattr(simulate_scada.urllib.request, "urlopen", urlopen)
    trips = Trips(random.Random(1))
    assert simulate_scada.post_round("key", random.Random(1), trips) == 1
    assert datetime.fromisoformat(sent[0]["measured_at"]) <= asked_at[0]
    assert trips.seen == {1}
