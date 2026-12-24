import uuid

FORM = {
    "access_code": "field-1234",
    "fault_type": "oil_leak",
    "reported_by": "Tech",
    "description": "leak",
}


def test_scan_report_and_reload(client, grid):
    url = f"/t/{grid[0].qr_token}"
    assert "No open faults" in client.get(url).text
    posted = client.post(f"{url}/faults", data=FORM, follow_redirects=False)
    assert posted.status_code == 303
    page = client.get(posted.headers["location"])
    assert "Fault saved." in page.text
    assert "Oil leak" in page.text


def test_wrong_code_saves_nothing_and_keeps_the_text(client, grid):
    url = f"/t/{grid[0].qr_token}/faults"
    response = client.post(url, data=FORM | {"access_code": "nope", "description": "long story"})
    assert response.status_code == 401
    assert "long story" in response.text
    assert "nope" not in response.text
    assert client.get("/api/faults").json()["total"] == 0


def test_html_in_description_is_escaped(client, grid):
    url = f"/t/{grid[0].qr_token}"
    page = client.post(f"{url}/faults", data=FORM | {"description": "<script>alert(1)</script>"})
    assert page.status_code == 200
    assert "<script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_form_errors_render_a_page(client, grid):
    url = f"/t/{grid[0].qr_token}/faults"
    assert client.post(url, data=FORM | {"reported_by": " "}).status_code == 422
    client.post(url, data=FORM)
    again = client.post(url, data=FORM)
    assert again.status_code == 409
    assert "already exists" in again.text
    assert client.post(f"/t/{grid[2].qr_token}/faults", data=FORM).status_code == 409


def test_unknown_token(client, grid):
    assert client.get(f"/t/{uuid.uuid4()}").status_code == 404
