from datetime import UTC, datetime, timedelta

from app.faults.models import Fault
from app.field.warnings import build
from app.scada.models import ScadaState
from app.visits.models import SiteVisit

NOW = datetime.now(UTC)


def fault(kind, days_ago, closed=True):
    moment = NOW - timedelta(days=days_ago)
    return Fault(
        fault_type=kind, opened_at=moment, closed_at=moment if closed else None, resolution="done"
    )


def visit(outcome, days_ago, note=""):
    moment = NOW - timedelta(days=days_ago)
    return SiteVisit(technician="Ada", cleared_at=moment, outcome=outcome, note=note)


def test_a_quiet_history_gives_no_warning():
    found = build([fault("fuse_blown", 10)], [visit("repaired", 5)], None)
    assert (found.urgent, found.earlier) == ([], [])


def test_an_open_hazard_is_urgent_and_listed_once():
    found = build([fault("oil_leak", 1, closed=False), fault("oil_leak", 90)], [], None)
    assert len(found.urgent) == 1 and "open now" in found.urgent[0]
    assert found.earlier == []


def test_earlier_hazards_fade_after_two_years():
    assert len(build([fault("insulation", 700)], [], None).earlier) == 1
    assert build([fault("insulation", 731)], [], None).earlier == []


def test_repeated_faults():
    assert build([fault("other", d) for d in (1, 2)], [], None).earlier == []
    found = build([fault("other", d) for d in (1, 2, 300)], [], None)
    assert "3 faults in the last 12 months" in found.earlier[0]


def test_unsafe_stays_urgent_until_a_repair():
    unsafe = visit("unsafe", 40, "loose cover")
    assert "loose cover" in build([], [unsafe], None).urgent[0]
    assert build([], [visit("not_repaired", 20), unsafe], None).urgent
    found = build([], [visit("repaired", 10), unsafe], None)
    assert found.urgent == [] and "A later crew reported a repair" in found.earlier[0]
    # A repair from before the site was marked unsafe changes nothing.
    assert build([], [unsafe, visit("repaired", 50)], None).urgent


def test_a_scada_alarm_comes_first():
    faults = [fault("oil_leak", 1, closed=False)]
    found = build(faults, [], ScadaState(alarm="earth_fault"))
    assert "earth fault" in found.urgent[0] and len(found.urgent) == 2
