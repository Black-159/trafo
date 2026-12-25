"""The field pages in Turkish: nothing left out, nothing left over, chosen by the phone."""

import html
import inspect
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.faults import service as faults
from app.main import api
from app.transformers import service as transformers
from app.visits import service as visits
from app.web import language, sign_in
from app.web.language import ENGLISH, TURKISH
from tests.conftest import KEY, ROOT
from tests.test_control_room import start_outage
from tests.test_field import FAULT, reading, send
from tests.test_start_of_job import NO_POWER, STEPS

TEXTS = dict(TURKISH.texts)
PLACEHOLDER = re.compile(r"{\w+}")
FIELD_TEMPLATES = ("_live", "_scada", "error", "field_base", "field_sign_in", "field_transformer")


class Strict(dict):
    """A missing translation is an error here. For people it would be an English sentence."""

    def get(self, key, default=None):
        return self[key]


@pytest.fixture(autouse=True)
def strict(monkeypatch):
    monkeypatch.setattr(TURKISH, "texts", Strict(TEXTS))


def read(answer):
    """What a person sees: the text without tags, scripts and styles."""
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", answer.text, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def assert_no_english(answer):
    seen = read(answer)
    for english, turkish in TEXTS.items():
        longest = max(PLACEHOLDER.split(english), key=len).strip(" .,:")
        if len(longest) > 5 and longest.lower() not in turkish.lower():
            assert not re.search(rf"\b{re.escape(longest)}\b", seen), longest
    return seen


@pytest.fixture
def usta(grid):
    """A technician with a Turkish phone, signed in at DEMO-0001."""
    url = f"/t/{grid[0].qr_token}"
    headers = {"Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7"}
    with TestClient(api, base_url="https://testserver", headers=headers) as phone:
        assert "Adınız ve soyadınız" in assert_no_english(phone.get(url))
        wrong = phone.post(f"{url}/sign-in", data={"name": "Ada", "code": "x"})
        assert "Kod yanlış." in assert_no_english(wrong)
        nameless = phone.post(f"{url}/sign-in", data={"name": " ", "code": "field-1234"})
        assert "Adınızı ve soyadınızı yazın." in assert_no_english(nameless)
        phone.post(f"{url}/sign-in", data={"name": "Ada", "code": "field-1234"})
        yield phone, url


# The whole job


def test_the_whole_job_in_turkish(usta, operator):
    phone, url = usta

    def page(answer=None):
        return assert_no_english(answer or phone.get(url))

    assert "SCADA verisi yok. Trafoyu enerjili kabul edin." in page()
    send(phone, reading(oil_temperature_c=61.5))
    assert "Enerjili Kesici kapalı, yağ 61,5 °C." in page()
    assert "sahada olduğunuzu görüyor" in page(phone.post(f"{url}/arrive"))
    assert "Ada zaten sahada görünüyor." in page(phone.post(f"{url}/arrive"))
    assert "Kimse tek başına çalışmaz" in page()
    early = page(phone.post(f"{url}/earthed", data=STEPS))
    assert "Operatör enerjinin kesilip kilitlendiğini henüz onaylamadı." in early
    assert "isteğinizi görüyor" in page(phone.post(f"{url}/ask-power-off"))
    assert "Operatör bekleniyor." in page()

    operator.post("/control-room/1/cut")
    assert "SCADA henüz doğrulamadı." in page()
    assert "Olcay enerjiyi zaten kesip kilitledi." in page(phone.post(f"{url}/ask-power-off"))
    send(phone, reading())
    assert "Uzak durun ve operatörü arayın." in page()
    assert "hâlâ gerilim gösteriyor" in page(phone.post(f"{url}/earthed", data=STEPS))
    later = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    send(phone, reading(measured_at=later, **NO_POWER))
    assert "SCADA'ya göre enerji yok Kesilme zamanı:" in page()

    missing = page(phone.post(f"{url}/earthed", data=STEPS | {"covered": ""}))
    assert "Her adımı ancak yaptıktan sonra işaretleyin." in missing
    assert "topraklamanın tamam olduğunu" in page(phone.post(f"{url}/earthed", data=STEPS))
    assert "Topraklandı ve kısa devre edildi Ada, " in page()

    for form, hint in (
        ({}, "Bir sonuç seçin."),
        ({"outcome": "repaired"}, "Herkes uzaklaşınca kutuyu işaretleyin."),
        ({"outcome": "unsafe", "everyone_clear": "yes"}, "Ne gördüğünüzü yazın."),
    ):
        assert hint in page(phone.post(f"{url}/clear", data=form))
    done = {"outcome": "not_repaired", "note": "parça yok", "everyone_clear": "yes"}
    assert "Sinyal gönderildi." in page(phone.post(f"{url}/clear", data=done))
    assert "Ada bu trafoda sahada görünmüyor." in page(phone.post(f"{url}/clear", data=done))
    assert "Ada: Onarılmadı parça yok" in page()


def test_every_warning_and_every_word(usta, session, grid):
    """All fault types, results, kinds of maintenance and alarms, open and from the past."""
    phone, url = usta
    assert "Bir arıza türü seçin." in assert_no_english(phone.post(f"{url}/faults", data={}))
    kinds = ("overheating", "oil_leak", "insulation", "fuse_blown", "mechanical", "other")
    for kind in kinds:
        assert "Arıza bildirildi." in read(phone.post(f"{url}/faults", data={"fault_type": kind}))
    assert "zaten var" in assert_no_english(phone.post(f"{url}/faults", data=FAULT))
    seen = assert_no_english(phone.get(url))
    assert "Yağ kaçağı: yangın ve kayma tehlikesi. Bu arıza şu an açık." in seen
    assert "Son 12 ayda 6 arıza oldu." in seen
    for number in range(1, 7):
        body = {"closed_by": "x", "resolution": "tamam"}
        phone.post(f"/api/faults/{number}/close", json=body, headers=KEY)
    for kind in ("inspection", "oil_test", "cleaning", "part_replacement"):
        body = {"transformer_id": 1, "kind": kind, "performed_by": "x"}
        phone.post("/api/maintenance", json=body, headers=KEY)
    for outcome in ("unsafe", "repaired"):
        phone.post(f"{url}/arrive")
        form = {"outcome": outcome, "note": "kapak gevşek", "everyone_clear": "yes"}
        phone.post(f"{url}/clear", data=form)
    session.merge(grid[0]).generation_kw = 85
    session.commit()
    seen = assert_no_english(phone.get(url))
    month = TURKISH.month(datetime.now(UTC))
    assert f"Son görülme {month}: tamam." in seen
    assert f"Ada burayı güvensiz olarak işaretledi ({month}): kapak gevşek." in seen
    assert "Sonraki ekip onarım bildirdi." in seen
    assert "85 kW güneş paneli veya jeneratör bağlı" in seen
    assert "Bakım: Parça değişimi" in seen
    for alarm in ("overload", "high_temperature", "gas_relay", "earth_fault"):
        send(phone, reading(alarm=alarm))
        assert "SCADA alarmı: " in assert_no_english(phone.get(url))


def test_old_scada_data_and_times_in_turkish(usta, session):
    phone, url = usta
    old = datetime(2026, 8, 9, 21, 30, tzinfo=UTC)
    send(phone, reading(measured_at=old.isoformat(), **NO_POWER))
    seen = assert_no_english(phone.get(url))
    # Midnight has passed in Istanbul.
    assert "Son ölçüm 10 Ağu 2026 00:30: enerji yok, kesici açık." in seen
    assert ENGLISH.time(old) == "10 Aug 2026 00:30"
    now = datetime.now(UTC)
    ages = [timedelta(0), timedelta(minutes=5), timedelta(hours=3), timedelta(days=4)]
    assert [TURKISH.age(now - age) for age in ages] == [
        "az önce", "5 dk önce", "3 saat önce", "4 gün önce",
    ]  # fmt: skip


def test_turkish_never_claims_safety_either(usta, operator):
    phone, url = usta
    phone.post(f"{url}/arrive")
    operator.post("/control-room/1/cut")
    send(phone, reading(**NO_POWER))
    phone.post(f"{url}/earthed", data=STEPS)
    seen = read(phone.get(url)).lower()
    assert "gerilim olmadığını kanıtlamaz" in seen
    for claim in ("güvenli ", "enerjisiz", "çalışabilir", "tehlike yok"):
        assert claim not in seen


def test_other_pages_in_turkish(usta, session, grid):
    phone, url = usta
    for path in ("/t/5b1f6d52-0000-4000-8000-000000000000", "/t/nonsense"):
        assert "Bu sayfa gösterilemiyor" in assert_no_english(phone.get(path))
    note = phone.get(url).text.split('id="live-note"')[1].split("</p>")[0]
    assert "Son güncelleme {time}." in note and "No update" not in note
    phone.cookies.delete("field")
    signed_out = phone.post(f"{url}/arrive")
    assert "Tekrar giriş yapın. Hiçbir şey gönderilmedi." in assert_no_english(signed_out)
    session.execute(text("UPDATE transformers SET is_active = false"))
    session.commit()
    phone.post(f"{url}/sign-in", data={"name": "Ada", "code": "field-1234"})
    closed = phone.post(f"{url}/faults", data=FAULT)
    assert "DEMO-0001 kodlu trafo hizmet dışı." in assert_no_english(closed)


def test_too_many_wrong_codes_in_turkish(usta):
    phone, url = usta
    for _ in range(11):
        answer = phone.post(f"{url}/sign-in", data={"name": "Ada", "code": "x"})
    assert "15 dakika sonra tekrar deneyin" in assert_no_english(answer)


def test_braces_typed_by_people_are_only_text(usta, operator):
    phone, url = usta
    phone.post(f"{url}/change-name")
    phone.post(f"{url}/sign-in", data={"name": "{0} {name} %s", "code": "field-1234"})
    phone.post(f"{url}/arrive")
    again = phone.post(f"{url}/arrive")
    assert again.status_code == 409 and "{0} {name} %s zaten sahada" in read(again)
    outage = start_outage(phone)
    form = {"outcome": "unsafe", "note": "{note} {}", "everyone_clear": "yes"}
    assert phone.post(f"{url}/clear", data=form).status_code == 200
    assert "{note} {}" in read(phone.get(url))
    assert "{note} {}" in read(operator.post(f"/control-room/1/restore/{outage}"))


# Which language


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("", "en"),
        ("tr", "tr"),
        ("tr-TR,tr;q=0.9,en-US;q=0.8", "tr"),
        ("en-US,en;q=0.9,tr;q=0.8", "en"),
        ("en;q=0.5, TR;q=0.8", "tr"),
        ("de-DE,de;q=0.9,tr;q=0.4", "tr"),
        ("de,fr", "en"),
        ("tr;q=0", "en"),
        ("tr;q=broken", "en"),
        ("trv,;;q=,*", "en"),
    ],
)
def test_the_language_of_the_phone(client, grid, header, expected):
    page = client.get(f"/t/{grid[0].qr_token}", headers={"Accept-Language": header})
    assert f'<html lang="{expected}">' in page.text


def test_the_choice_on_the_page_wins(usta):
    phone, url = usta
    assert ">English</button>" in phone.get(url).text
    english = phone.post(f"{url}/language", data={"language": "en"})
    assert "Starting work?" in english.text and ">Türkçe</button>" in english.text
    assert "Starting work?" in phone.get(url).text
    phone.post(f"{url}/language", data={"language": "xx"})
    assert "Starting work?" in phone.get(url).text
    assert "İşe mi başlıyorsunuz?" in phone.post(f"{url}/language", data={"language": "tr"}).text


def test_the_control_room_and_the_api_stay_in_english(usta, operator):
    phone, url = usta
    phone.post(f"{url}/arrive")
    turkish = {"Accept-Language": "tr"}
    send(phone, reading())
    for path in ("/control-room", "/control-room/1", "/control-room/99"):
        answer = operator.get(path, headers=turkish)
        assert '<html lang="en">' in answer.text and "Sahada" not in answer.text
    assert "Energized" in operator.get("/control-room/1", headers=turkish).text
    unknown = phone.get("/api/transformers/99")
    assert unknown.json()["detail"] == "Transformer 99 not found"


# The list of texts itself


def test_every_refusal_can_be_translated():
    """Some of them need two people at the same moment, so the pages above never show them."""
    for function in (
        visits.arrive,
        visits._my_visit,
        visits.request_power_off,
        visits.report_earthed,
        visits._mark_clear,
        faults.open_fault,
        transformers.get_active,
        transformers.get_by_token,
        sign_in.check,
    ):
        refusals = re.findall(r'raise \w+\(\s*(f?)"([^"]+)"', inspect.getsource(function))
        assert refusals, function.__name__
        for is_f_string, message in refusals:
            assert not is_f_string and message in TEXTS, message


def test_placeholders_match():
    for english, turkish in TEXTS.items():
        assert sorted(PLACEHOLDER.findall(english)) == sorted(PLACEHOLDER.findall(turkish)), english


def test_no_translation_is_left_over():
    files = [*(ROOT / "app").rglob("*.py"), *(ROOT / "app/web/templates").glob("*.html")]
    source = " ".join(" ".join(path.read_text(encoding="utf-8").split()) for path in files)
    source = re.sub(r'" "', "", source)  # sentences split over two lines
    for english in TEXTS:
        as_name = english.lower().replace(" ", "_")
        assert english in source or as_name in source, english


def test_field_templates_hold_no_text_of_their_own():
    folder = Path(language.__file__).parent / "templates"
    for name in FIELD_TEMPLATES:
        source = (folder / f"{name}.html").read_text(encoding="utf-8")
        source = re.sub(r"{#.*?#}|{%.*?%}|{{.*?}}", " ", source, flags=re.S)
        source = re.sub(r"  \.top {.*?}", "", source)
        words = re.sub(r"<[^>]+>", " ", source).replace("SCADA", "")
        assert not re.search(r"[A-Za-z]{2,}", words), (name, words.split())
