"""Stands in for a real SCADA system: posts a reading for every transformer, again and again.

A transformer with an ongoing outage is reported without power and with an open breaker. An open
overheating or insulation fault raises an alarm while there is power. Now and then a gas relay
trips by itself: nobody tells the app, it has to notice.

    python -m scripts.simulate_scada [--interval 30] [--once]
"""

import argparse
import json
import math
import os
import random
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime

API_URL = os.environ.get("API_URL", "http://localhost:8000")
ALARMS = {"overheating": "high_temperature", "insulation": "earth_fault"}
TRIP_CHANCE = 0.05  # per round, so about once in ten minutes


class Trips:
    """Transformers that switched themselves off, until the operator restores their power."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.chance = 1.0  # the first one comes at once, so that a demo does not have to wait
        self.seen: set[int] = set()  # reported in an earlier round
        self.is_recorded: dict[int, bool] = {}

    def update(self, out: set[int], faulty: set[int]) -> set[int]:
        for key in list(self.is_recorded):
            if key in out:
                self.is_recorded[key] = True
            elif self.is_recorded[key]:
                del self.is_recorded[key]
        quiet = sorted(self.seen - out - faulty - self.is_recorded.keys())
        # Never a second one while the first still waits for the operator.
        if quiet and all(self.is_recorded.values()) and self.rng.random() < self.chance:
            self.is_recorded[self.rng.choice(quiet)] = False
            self.chance = TRIP_CHANCE
        return set(self.is_recorded)


def make_reading(
    transformer: dict,
    is_out: bool,
    alarm: str | None,
    now: datetime,
    rng: random.Random,
    is_tripped: bool = False,
) -> dict:
    is_out = is_out or is_tripped
    if is_out:
        temperature = 20 + rng.uniform(-2, 2)
    else:
        load = 0.55 + 0.25 * math.sin((now.hour - 13) / 24 * 2 * math.pi)
        temperature = 35 + 40 * load + rng.uniform(-3, 3)
        if alarm == "high_temperature":
            temperature += 35
    return {
        "transformer_id": transformer["id"],
        "energized": not is_out,
        "breaker": "open" if is_out else "closed",
        "oil_temperature_c": round(temperature, 1),
        "alarm": "gas_relay" if is_tripped else None if is_out else alarm,
        "measured_at": now.isoformat(),
    }


def _get_all(path: str) -> list[dict]:
    items: list[dict] = []
    separator = "&" if "?" in path else "?"
    while True:
        url = f"{API_URL}{path}{separator}limit=200&offset={len(items)}"
        with urllib.request.urlopen(url, timeout=10) as response:
            page = json.load(response)
        items += page["items"]
        if len(items) >= page["total"] or not page["items"]:
            return items


def post_round(api_key: str, rng: random.Random, trips: Trips) -> int:
    # The clock is read first. Otherwise a reading could show power at a moment after a switch
    # was opened, only because the list of outages is a second older.
    now = datetime.now(UTC)
    out = {outage["transformer_id"] for outage in _get_all("/api/outages?ongoing=true")}
    faults = _get_all("/api/faults?status=open")
    alarms = {
        fault["transformer_id"]: ALARMS[fault["fault_type"]]
        for fault in faults
        if fault["fault_type"] in ALARMS
    }
    tripped = trips.update(out, {fault["transformer_id"] for fault in faults})
    readings = [
        make_reading(
            transformer,
            transformer["id"] in out,
            alarms.get(transformer["id"]),
            now,
            rng,
            transformer["id"] in tripped,
        )
        for transformer in _get_all("/api/transformers")
    ]
    for start in range(0, len(readings), 1000):
        request = urllib.request.Request(
            f"{API_URL}/api/scada/readings",
            data=json.dumps(readings[start : start + 1000]).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": api_key},
        )
        urllib.request.urlopen(request, timeout=10).close()
    trips.seen = {reading["transformer_id"] for reading in readings}
    return len(readings)


def main() -> None:
    parser = argparse.ArgumentParser(description="Send simulated SCADA readings")
    parser.add_argument("--interval", type=float, default=30, help="seconds between rounds")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    rng = random.Random()
    trips = Trips(rng)

    while True:
        try:
            print(f"{post_round(os.environ['API_KEY'], rng, trips)} readings sent", flush=True)
        except urllib.error.URLError as error:  # the API may still be starting
            print(f"Could not send: {error}", flush=True)
            if args.once:
                raise SystemExit(1) from error
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
