import json
import time
import uuid

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.web import sign_in
from tests.conftest import KEY

ASK = "Your full name"


def cookie(area, name="Ada", until=None):
    content = {"name": name, "until": until or time.time() + 99}
    payload = json.dumps(content).encode().hex()
    return f"{payload}.{sign_in._sign(area, payload)}"


def test_nothing_is_shown_or_sent_before_signing_in(client, grid):
    url = f"/t/{grid[0].qr_token}"
    page = client.get(url).text
    assert ASK in page
    assert "never proves" in page
    assert "SCADA" not in page
    for path in ("faults", "arrive", "clear"):
        answer = client.post(f"{url}/{path}", data={"fault_type": "other"})
        assert answer.status_code == 401
        assert "Nothing was sent" in answer.text
    assert client.get("/api/faults").json()["total"] == 0
    assert client.get("/api/control-room", headers=KEY).json() == []


def test_the_control_room_is_closed_too(client, grid):
    assert "DEMO-0001" not in client.get("/control-room/1").text
    assert client.post("/control-room/1/cut").status_code == 401
    assert client.get("/api/outages").json()["total"] == 0


def test_forged_expired_and_foreign_cookies_are_refused(client, grid):
    url = f"/t/{grid[0].qr_token}"
    good = cookie(sign_in.FIELD)
    payload, _, signature = good.partition(".")
    other_name = json.dumps({"name": "Can", "until": time.time() + 99}).encode().hex()
    refused = {
        "empty": "",
        "no signature": payload,
        "wrong signature": f"{payload}.{'0' * 64}",
        "changed name": f"{other_name}.{signature}",
        "expired": cookie(sign_in.FIELD, until=time.time() - 1),
        "from the other area": cookie(sign_in.CONTROL_ROOM),
        "not hex": f"zz.{signature}",
    }
    for case, value in refused.items():
        client.cookies.clear()
        client.cookies.set("field", value)
        assert ASK in client.get(url).text, case
    client.cookies.clear()
    client.cookies.set("field", good)
    assert "Signed in as Ada" in client.get(url).text


def test_a_field_cookie_does_not_open_the_control_room(crew):
    client, _ = crew
    client.cookies.set("operator", client.cookies["field"], path="/control-room")
    assert ASK in client.get("/control-room").text


def test_the_areas_stay_apart_even_with_the_same_code(client, grid, monkeypatch):
    same = sign_in.get_settings().model_copy(update={"field_access_code": "test-api-key"})
    monkeypatch.setattr(sign_in, "get_settings", lambda: same)
    client.cookies.set("operator", cookie(sign_in.FIELD))
    assert ASK in client.get("/control-room").text


def test_changing_the_code_signs_everybody_out(crew, monkeypatch):
    client, url = crew
    assert "Signed in as Ada" in client.get(url).text
    changed = sign_in.get_settings().model_copy(update={"field_access_code": "another-code"})
    monkeypatch.setattr(sign_in, "get_settings", lambda: changed)
    assert ASK in client.get(url).text


def test_cookie_is_protected_and_holds_no_code(client, grid):
    form = {"name": "Şükrü Öz", "code": "field-1234"}
    answer = client.post(f"/t/{grid[0].qr_token}/sign-in", data=form, follow_redirects=False)
    header = answer.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/t"):
        assert flag in header
    assert b"field-1234".hex() not in header and "field-1234" not in header
    assert "Signed in as Şükrü Öz" in client.get(f"/t/{grid[0].qr_token}").text


def test_change_name(crew):
    client, url = crew
    assert ASK in client.post(f"{url}/change-name").text
    assert ASK in client.get(url).text


def test_a_name_is_required(client, grid):
    url = f"/t/{grid[0].qr_token}/sign-in"
    for name in ("", "   ", "x" * 101, "a\x00b"):
        answer = client.post(url, data={"name": name, "code": "field-1234"})
        assert answer.status_code == 422
        assert "Enter your full name" in answer.text


@pytest.mark.parametrize(("area", "code"), [("field", "field-1234"), ("operator", "test-api-key")])
def test_guessing_a_code_is_stopped(client, grid, area, code):
    url = f"/t/{grid[0].qr_token}" if area == "field" else "/control-room"
    answers = [
        client.post(f"{url}/sign-in", data={"name": "x", "code": f"{i}"}).status_code
        for i in range(12)
    ]
    assert answers == [401] * 10 + [429] * 2
    # Even the right code has to wait, otherwise guessing could go on.
    assert client.post(f"{url}/sign-in", data={"name": "x", "code": code}).status_code == 429


def test_a_known_field_code_does_not_reset_operator_guesses(client, grid):
    field = {"name": "x", "code": "field-1234"}
    for i in range(10):
        client.post("/control-room/sign-in", data={"name": "x", "code": f"{i}"})
        client.post(f"/t/{grid[0].qr_token}/sign-in", data=field)
    answer = client.post("/control-room/sign-in", data={"name": "x", "code": "test-api-key"})
    assert answer.status_code == 429


def test_pages_are_never_cached(crew, operator):
    client, url = crew
    pages = (client.get(url), operator.get("/control-room"), operator.get("/control-room/1"))
    assert [page.headers["cache-control"] for page in pages] == ["no-store"] * 3


def test_errors_are_pages_for_people_and_json_for_programs(client, operator):
    for page in (
        client.get(f"/t/{uuid.uuid4()}"),
        client.get("/t/not-a-code"),
        operator.get("/control-room/99"),
        operator.get("/control-room/abc"),
    ):
        assert page.status_code in (404, 422)
        assert "This page cannot be shown" in page.text
    assert client.get("/api/transformers/99").json() == {"detail": "Transformer 99 not found"}


def make_settings(**changes):
    values = {
        "database_url": "postgresql+psycopg://x/x",
        "api_key": "change-me-api-key",
        "field_access_code": "1234",
        "base_url": "http://localhost:8000",
    }
    return Settings(_env_file=None, **(values | changes))


def test_example_secrets_are_refused_in_public():
    make_settings()
    make_settings(base_url="https://grid.example", api_key="a-real-secret-key")
    with pytest.raises(ValidationError, match="replace the change-me secrets"):
        make_settings(base_url="https://grid.example")


def test_a_refused_secret_stays_out_of_the_log():
    with pytest.raises(ValidationError) as error:
        make_settings(api_key="too-short")
    assert "too-short" not in str(error.value)


def test_session_secret_differs_per_start_unless_set():
    assert make_settings().session_secret != make_settings().session_secret
