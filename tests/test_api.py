from io import BytesIO
from pathlib import Path

import pytest

from app.detector import scan_file
from app.detector.email_parser import MAX_BYTES, MAX_TAGS

URL = "/api/scan"
SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def upload(client, data, filename="message.txt"):
    return client.post(URL, data={"file": (BytesIO(data), filename)})


def assert_error(response, status, code):
    assert response.status_code == status
    assert response.is_json
    payload = response.get_json()
    assert set(payload) == {"error"}
    assert payload["error"]["code"] == code
    assert payload["error"]["message"]


@pytest.mark.parametrize("name, score, level", [
    ("impersonation.txt", 25, "Medium"),
    ("password_request.txt", 15, "Low"),
    ("attachment.eml", 20, "Medium"),
    ("high_risk.eml", 65, "High"),
])
def test_upload_matches_cli_engine(client, name, score, level):
    path = SAMPLES / name
    response = upload(client, path.read_bytes(), name.upper())
    assert response.status_code == 200
    assert response.is_json
    result = response.get_json()
    expected = scan_file(path)
    assert result["risk_score"] == score
    assert result["risk_level"] == level
    assert result.pop("scan_id") > 0
    assert result.pop("duration_ms") >= 0
    expected.pop("duration_ms")
    assert result == expected


def test_upload_uses_memory_stream_instead_of_local_file(client, monkeypatch):
    def check_stream(filename, *, stream):
        assert isinstance(stream, BytesIO)
        return scan_file(filename, stream=stream)

    monkeypatch.setattr("app.api.scan_file", check_stream)
    response = upload(client, b"Urgent!", "samples/legitimate.txt")
    assert response.status_code == 200
    assert response.get_json()["risk_score"] == 15


def test_pasted_text_and_response_structure(client):
    text = "Urgent! Enter your password immediately. Send us your password."
    response = client.post(URL, json={"text": text})
    assert response.status_code == 200
    result = response.get_json()
    assert set(result) == {
        "risk_score", "risk_level", "assessment", "indicators", "checks_performed",
        "checks_unavailable", "warnings", "duration_ms", "scan_id",
    }
    assert result["risk_score"] == 30
    assert result["risk_level"] == "Medium"
    assert "Heuristic" in result["assessment"]
    assert result["duration_ms"] >= 0
    assert result["warnings"] == []
    assert len(result["indicators"]) == 2
    for item in result["indicators"]:
        assert item["rule"] in result["checks_performed"]
        assert item["points"] == 15
        assert item["category"] == "Content"
        assert item["explanation"]
    assert "Executable attachment" in result["checks_unavailable"]
    assert "IP-based URL" in result["checks_performed"]


@pytest.mark.parametrize("payload", [
    {}, [], "hello", {"text": None}, {"text": 7}, {"text": ["mail"]},
    {"text": "hello", "file": "also.eml"}, {"text": "hello", "extra": True},
])
def test_invalid_json_shape(client, payload):
    assert_error(client.post(URL, json=payload), 400, "invalid_request")


@pytest.mark.parametrize("body", [
    b"", b"{", b"null", b'{"text":"a","text":"b"}', b'{"text":"\xff"}',
    b'{"text":"\\ud800"}', b"[" * 1500 + b"]" * 1500,
])
def test_bad_json(client, body):
    response = client.post(URL, data=body, content_type="application/json")
    assert_error(response, 400, "invalid_request")


@pytest.mark.parametrize("text", ["", " \r\n\t", "\ufeff  ", "\u2003"])
def test_empty_messages(client, text):
    assert_error(client.post(URL, json={"text": text}), 400, "empty_message")
    assert_error(upload(client, text.encode()), 400, "empty_message")


@pytest.mark.parametrize("case", ["two", "mixed", "other", "unnamed", "text_only"])
def test_require_exactly_one_named_file(client, case):
    file = (BytesIO(b"Hello"), "test.txt")
    if case == "two":
        fields = {"file": [file, (BytesIO(b"Another"), "other.txt")]}
    elif case == "mixed":
        fields = {"file": file, "text": "Another source"}
    elif case == "other":
        fields = {"other": file}
    elif case == "unnamed":
        fields = {"file": (BytesIO(b"Hello"), "")}
    else:
        fields = {"text": "Hello"}
    response = client.post(URL, data=fields, content_type="multipart/form-data")
    assert_error(response, 400, "invalid_request")


def test_unsupported_and_invalid_requests(client):
    assert_error(client.post(URL), 400, "invalid_request")
    assert_error(client.post(URL, data="hello", content_type="text/plain"), 415, "unsupported_media_type")
    assert_error(client.post(URL + "?text=extra", json={"text": "Hello"}), 400, "invalid_request")
    assert_error(client.post(URL, data=b"bad", content_type="multipart/form-data"), 400, "invalid_request")
    response = client.get(URL)
    assert_error(response, 405, "method_not_allowed")
    assert "POST" in response.headers["Allow"]


@pytest.mark.parametrize("name", ["file", "email.txt.exe", "document.pdf"])
def test_unsupported_file(client, name):
    assert_error(upload(client, b"Hello", name), 415, "unsupported_file_type")


def test_message_size_in_utf8_bytes(client):
    text = "é" * (MAX_BYTES // 2)
    body = ('{"text":"' + text + '"}').encode()
    assert client.post(URL, data=body, content_type="application/json").status_code == 200
    oversized = ('{"text":"' + text + 'x"}').encode()
    response = client.post(URL, data=oversized, content_type="application/json")
    assert_error(response, 413, "message_too_large")


@pytest.mark.parametrize("extra", [0, 1])
def test_multipart_message_limit(client, extra):
    # Construct the envelope directly to avoid the test client's temporary file spool.
    body = (
        b'--test\r\nContent-Disposition: form-data; name="file"; filename="mail.txt"\r\n\r\n'
        + b"a" * (MAX_BYTES + extra) + b"\r\n--test--\r\n"
    )
    response = client.post(URL, data=body, content_type="multipart/form-data; boundary=test")
    if extra:
        assert_error(response, 413, "message_too_large")
    else:
        assert response.status_code == 200


def test_http_limits(client):
    limit = client.application.config["MAX_CONTENT_LENGTH"]
    assert MAX_BYTES < limit <= 2 * MAX_BYTES
    response = client.post(URL, data=b" " * (limit + 1), content_type="application/json")
    assert_error(response, 413, "request_too_large")
    parts = {"file": [(BytesIO(b"x"), "mail.txt") for _ in range(9)]}
    assert_error(client.post(URL, data=parts), 413, "request_too_large")


def test_recoverable_eml_returns_warning(client):
    data = b"Content-Type: text/plain; charset=unknown-test\n\nUrgent"
    response = upload(client, data, "message.eml")
    assert response.status_code == 200
    assert response.get_json()["warnings"]
    assert response.get_json()["risk_score"] == 15


def test_unusable_message(client):
    assert_error(upload(client, b"binary\x00file"), 422, "invalid_message")
    for data in (b"no headers", b"Content-Type: multipart/mixed; boundary=lost\n\nbroken"):
        assert_error(upload(client, data, "broken.eml"), 422, "invalid_message")
    response = client.post(URL, json={"text": "<p>" * (MAX_TAGS + 1)})
    assert_error(response, 422, "invalid_message")


def test_sensitive_input_stays_out_of_responses_and_logs(client, caplog):
    token = "private-marker-827"
    data = f"From: {token}@example.org\n\n{token}".encode()
    for filename, status in [("mail.txt", 200), ("file.pdf", 415)]:
        response = upload(client, data, token + filename)
        assert response.status_code == status
        assert token not in response.get_data(as_text=True)
    assert token not in caplog.text


def test_internal_error_hides_exception_details(client, monkeypatch, caplog):
    def fail(data):
        raise RuntimeError(data)

    monkeypatch.setattr("app.api.scan_email", fail)
    response = client.post(URL, json={"text": "sensitive-value"})
    assert_error(response, 500, "scan_failed")
    assert "sensitive-value" not in response.get_data(as_text=True)
    assert "sensitive-value" not in caplog.text
