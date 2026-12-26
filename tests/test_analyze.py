import importlib
from io import BytesIO
from pathlib import Path

import pytest

from app import MAX_ROWS, MAX_UPLOAD_BYTES, app

pytest.importorskip("openpyxl")


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    return app.test_client()


def fake_classify(text):
    priority = "high" if "urgent" in text.lower() else "low"
    return {
        "category": "Technical Support",
        "priority": priority,
        "route_to": "IT Team",
    }


def post_file(client, filename, content):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return client.post(
        "/analyze",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def test_no_file(client):
    response = client.post("/analyze", data={})
    assert response.status_code == 400
    assert response.get_json()["error"] == "No file was uploaded."


def test_empty_filename(client):
    response = post_file(client, "", b"query\nhello\n")
    assert response.status_code == 400
    assert response.get_json()["error"] == "No file was uploaded."


def test_wrong_file_type(client):
    response = post_file(client, "notes.txt", b"query\nhello\n")
    assert response.status_code == 400
    body = response.get_json()
    assert "Unsupported file type" in body["error"]


def test_no_text_column(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    response = post_file(client, "tickets.csv", "name,email\nAda,ada@example.com\n")
    assert response.status_code == 400
    assert "No text column found" in response.get_json()["error"]


def test_no_rows(client):
    response = post_file(client, "tickets.csv", "query,id\n")
    assert response.status_code == 400
    assert response.get_json()["error"] == "The file has no rows."


def test_unreadable_csv(client):
    response = post_file(client, "tickets.csv", b"\xff\xfe\x00not-a-csv")
    assert response.status_code == 400
    assert "could not be read" in response.get_json()["error"]


def test_unreadable_excel(client):
    response = post_file(client, "tickets.xlsx", b"this is not a workbook")
    assert response.status_code == 400
    assert "could not be read" in response.get_json()["error"]


def test_unreadable_json(client):
    response = post_file(client, "tickets.json", b"{not json")
    assert response.status_code == 400
    assert "could not be read" in response.get_json()["error"]


def test_skips_empty_text_rows(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    csv_text = "id,query\n1,Printer is urgent\n\n2,   \n3,\n4,Need a new mouse\n"
    response = post_file(client, "tickets.csv", csv_text)
    assert response.status_code == 200
    body = response.get_json()
    assert body["skipped"] == 3
    assert body["total_tickets"] == 2
    assert body["high_priority_count"] == 1
    assert [ticket["text"] for ticket in body["tickets"]] == [
        "Printer is urgent",
        "Need a new mouse",
    ]


def test_all_empty_text_is_an_error(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    response = post_file(client, "tickets.csv", "query\n\n  \n")
    assert response.status_code == 400
    assert "no ticket text" in response.get_json()["error"]


def test_missing_ids_get_a_fallback(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    csv_text = "query,id\nFirst ticket,\nSecond ticket,15\nThird ticket,\n"
    response = post_file(client, "tickets.csv", csv_text)
    assert response.status_code == 200
    ids = [ticket["id"] for ticket in response.get_json()["tickets"]]
    assert ids == [1, 15, 3]


def test_missing_id_column_uses_row_numbers(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    response = post_file(client, "tickets.csv", "Description\nPassword reset\n")
    assert response.status_code == 200
    ticket = response.get_json()["tickets"][0]
    assert ticket["id"] == 1
    assert ticket["text"] == "Password reset"
    assert ticket["route_to"] == "IT Team"


def test_row_limit(client, monkeypatch):
    def fail_if_called(_text):
        raise AssertionError("rows over the limit should not be classified")

    monkeypatch.setattr("app.classify", fail_if_called)
    lines = "\n".join(["query"] + [f"ticket {number}" for number in range(MAX_ROWS + 1)])
    response = post_file(client, "tickets.csv", lines + "\n")
    assert response.status_code == 400
    assert "2,000" in response.get_json()["error"]


def test_row_limit_boundary_is_accepted(client, monkeypatch):
    monkeypatch.setattr("app.classify", fake_classify)
    lines = "\n".join(["query"] + [f"ticket {number}" for number in range(MAX_ROWS)])
    response = post_file(client, "tickets.csv", lines + "\n")
    assert response.status_code == 200
    assert response.get_json()["total_tickets"] == MAX_ROWS
    assert response.get_json()["skipped"] == 0


def test_file_over_4mb_is_rejected(client):
    response = post_file(client, "tickets.csv", b"x" * (MAX_UPLOAD_BYTES + 1))
    assert response.status_code == 413
    assert response.is_json
    assert response.get_json()["error"] == "File is larger than 4 MB."


def test_file_at_4mb_is_not_rejected_for_size(client):
    response = post_file(client, "tickets.csv", b"x" * MAX_UPLOAD_BYTES)
    assert response.status_code == 400
    assert response.status_code != 413


def test_models_load_from_file_location_not_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    import utils.classify as classify

    reloaded = importlib.reload(classify)
    assert reloaded.MODEL_DIR == Path(reloaded.__file__).resolve().parent.parent
    assert (reloaded.MODEL_DIR / "Category_model.pkl").is_file()
    result = reloaded.classify("My payment got deducted twice, please refund urgently")
    assert {"category", "priority", "route_to"} <= set(result)


def test_ticket_text_is_rendered_with_text_content():
    script = Path("static/script.js").read_text(encoding="utf-8")
    assert "textContent" in script
    assert "innerHTML" not in script
    assert "data.error" in script
