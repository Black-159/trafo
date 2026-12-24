import uuid

from app.transformers import qr
from tests.conftest import KEY


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_list_filters_and_pages(client, grid):
    page = client.get("/api/transformers", params={"limit": 2}).json()
    assert page["total"] == 3
    assert [t["code"] for t in page["items"]] == ["DEMO-0001", "DEMO-0002"]
    rest = client.get("/api/transformers", params={"limit": 2, "offset": 2}).json()
    assert [t["code"] for t in rest["items"]] == ["DEMO-0003"]
    assert client.get("/api/transformers", params={"district_id": 2}).json()["total"] == 1


def test_page_limits(client):
    for params in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert client.get("/api/transformers", params=params).status_code == 422


def test_unknown_transformer(client):
    assert client.get("/api/transformers/99").status_code == 404
    assert client.get("/api/transformers/99/history").status_code == 404


def test_public_reads_never_leak_the_qr_token(client, grid):
    token = str(grid[0].qr_token)
    for path in ("/api/transformers", "/api/transformers/1", "/api/transformers/1/history"):
        assert token not in client.get(path).text


def test_qr_needs_key(client, grid):
    assert client.get("/api/transformers/1/qr.svg").status_code == 401
    response = client.get("/api/transformers/1/qr.svg", headers=KEY)
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.content == qr.svg(f"https://grid.example/t/{grid[0].qr_token}")


def test_field_url_ignores_trailing_slash():
    token = uuid.uuid4()
    assert qr.field_url("https://x.example/", token) == f"https://x.example/t/{token}"
