import os

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://trafo:trafo@localhost:5432/trafo_test"
)
if not TEST_URL.rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Tests delete every row: the database name must end in _test")
os.environ.update(
    DATABASE_URL=TEST_URL,
    API_KEY="test-api-key",
    FIELD_ACCESS_CODE="field-1234",
    BASE_URL="https://grid.example",
)

from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.db import get_engine  # noqa: E402
from app.main import api  # noqa: E402
from app.models import District, Transformer  # noqa: E402
from app.web import sign_in  # noqa: E402

KEY = {"X-API-Key": "test-api-key"}
ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated() -> None:
    command.upgrade(Config(ROOT / "alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean(migrated) -> None:
    for area in (sign_in.FIELD, sign_in.CONTROL_ROOM):
        sign_in.throttle.succeed(f"{area.cookie}:testclient")
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "TRUNCATE site_visits, scada_states, maintenance_logs, outages, faults, "
                "transformers, "
                "district_customer_counts, districts RESTART IDENTITY"
            )
        )


@pytest.fixture
def session():
    with Session(get_engine()) as db:
        yield db


@pytest.fixture
def client():
    with TestClient(api, base_url="https://testserver") as test_client:
        yield test_client


@pytest.fixture
def grid(session) -> list[Transformer]:
    """Two districts, three transformers. The third is out of service."""
    session.add_all([District(name="Alfa"), District(name="Beta")])
    session.flush()
    rows = [
        Transformer(
            code=f"DEMO-000{i}",
            district_id=d,
            rated_power_kva=400,
            customer_count=480,
            installed_on=date(2015, 1, 1),
            is_active=active,
        )
        for i, d, active in ((1, 1, True), (2, 2, True), (3, 1, False))
    ]
    session.add_all(rows)
    session.commit()
    return rows


@pytest.fixture
def crew(client, grid):
    """A technician's phone, signed in as Ada at DEMO-0001, and the address of that page."""
    url = f"/t/{grid[0].qr_token}"
    page = client.post(f"{url}/sign-in", data={"name": "Ada", "code": "field-1234"})
    assert page.status_code == 200
    return client, url


@pytest.fixture
def operator(grid):
    """The operator's browser."""
    with TestClient(api, base_url="https://testserver") as browser:
        form = {"name": "Olcay", "code": "test-api-key"}
        assert browser.post("/control-room/sign-in", data=form).status_code == 200
        yield browser


@pytest.fixture
def metrics_fixture() -> None:
    sql = (ROOT / "tests/metrics_fixture.sql").read_text(encoding="utf-8")
    with get_engine().begin() as connection:
        connection.exec_driver_sql(sql)
