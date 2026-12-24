import random
from datetime import UTC, datetime

from app.scada.schemas import Reading
from scripts.simulate_scada import make_reading

TRANSFORMER = {"id": 7}


def simulate(is_out, alarm=None, hour=12):
    now = datetime(2026, 3, 1, hour, tzinfo=UTC)
    reading = make_reading(TRANSFORMER, is_out, alarm, now, random.Random(1))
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
