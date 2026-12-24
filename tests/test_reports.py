"""Expected numbers are worked out by hand in metrics_fixture.sql."""

import pytest
from sqlalchemy import text

URL = "/api/reports/reliability"
MARCH = {"district_id": 1, "from": "2026-03", "to": "2026-03"}


def test_metrics_match_hand_calculation(client, metrics_fixture):
    report = client.get(URL, params=MARCH).json()
    assert report["customers_served"] == 10000
    assert report["total"] == {
        "outage_count": 3,
        "saidi_minutes": 21.0,
        "saifi": 0.35,
        "caidi_minutes": 60.0,
    }
    assert report["unplanned"] == {
        "outage_count": 2,
        "saidi_minutes": 15.0,
        "saifi": 0.15,
        "caidi_minutes": 100.0,
    }
    assert report["planned"] == {
        "outage_count": 1,
        "saidi_minutes": 6.0,
        "saifi": 0.2,
        "caidi_minutes": 30.0,
    }
    assert report["open_outages"] == 1


def test_missing_month_is_an_error_not_a_guess(client, metrics_fixture):
    response = client.get(URL, params=MARCH | {"to": "2026-05"})
    assert response.status_code == 409
    assert response.json()["missing_months"] == ["2026-04", "2026-05"]


def test_istanbul_month_boundary_and_average_denominator(client, session, metrics_fixture):
    # 31 March 22:30 UTC is 1 April 01:30 in Istanbul, so it belongs to April.
    session.execute(text("INSERT INTO district_customer_counts VALUES (1, '2026-04-01', 20000)"))
    session.commit()
    april = client.get(URL, params=MARCH | {"from": "2026-04", "to": "2026-04"}).json()
    assert april["total"]["outage_count"] == 1
    assert april["total"]["saidi_minutes"] == 6.0  # 60 min x 2000 / 20000
    both = client.get(URL, params=MARCH | {"to": "2026-04"}).json()
    assert both["customers_served"] == 15000
    assert both["total"]["saidi_minutes"] == 22.0  # (210000 + 120000) / 15000


def test_quiet_month_has_no_caidi(client, session, metrics_fixture):
    session.execute(text("INSERT INTO district_customer_counts VALUES (1, '2026-01-01', 10000)"))
    session.commit()
    report = client.get(URL, params=MARCH | {"from": "2026-01", "to": "2026-01"}).json()
    assert report["total"] == {
        "outage_count": 0,
        "saidi_minutes": 0,
        "saifi": 0,
        "caidi_minutes": None,
    }


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"district_id": 99}, 404),
        ({"from": "2026-04"}, 422),
        ({"from": "2026-13"}, 422),
        ({"from": "2020-01"}, 422),
    ],
)
def test_bad_requests(client, metrics_fixture, changes, status):
    assert client.get(URL, params=MARCH | changes).status_code == status


def test_worst_transformers(client, metrics_fixture):
    rows = client.get(
        "/api/reports/worst-transformers", params={"from": "2026-03", "to": "2026-03"}
    ).json()
    assert rows == [
        {
            "transformer_id": 1,
            "code": "DEMO-0001",
            "district_id": 1,
            "fault_count": 2,
            "mttr_hours": 3.0,
        }
    ]
