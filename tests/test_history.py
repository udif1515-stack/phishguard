from datetime import UTC, datetime
from io import BytesIO

import pytest
from sqlalchemy import event, inspect, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable

from app import create_app, repository
from app.detector.models import Rule
from app.models import Base, Indicator, Scan


def submit(client, message="Urgent! Send your password."):
    response = client.post("/api/scan", json={"text": message})
    assert response.status_code == 200
    return response.get_json()


def test_empty_history_and_stats(client):
    assert client.get("/api/history").get_json() == {
        "page": 1, "per_page": 10, "total": 0, "scans": [],
    }
    assert client.get("/api/stats").get_json() == {
        "total_scans": 0,
        "risk_counts": {"Low": 0, "Medium": 0, "High": 0, "Critical": 0},
        "average_processing_time_ms": None,
    }


def test_save_and_expand(client):
    live = submit(client)
    detail = client.get(f"/api/history/{live['scan_id']}")
    assert detail.status_code == 200
    assert detail.cache_control.no_store
    saved = detail.get_json()
    assert saved["id"] == live["scan_id"]
    assert saved["input_type"] == "Text"
    assert saved["risk_score"] == live["risk_score"]
    assert saved["risk_level"] == live["risk_level"]
    assert saved["processing_time_ms"] == live["duration_ms"]
    assert datetime.fromisoformat(saved["created_at"]).tzinfo == UTC
    findings = saved.pop("indicators")
    assert {item["rule_id"] for item in findings} == {"URGENT", "PASSWORD"}
    assert sum(item["points"] for item in findings) == saved["risk_score"]
    assert all(item["category"] == "Content" and item["description"] for item in findings)
    assert client.get("/api/history").get_json()["scans"] == [saved]


@pytest.mark.parametrize("extension", ["txt", "EML"])
def test_upload_type_and_no_indicators(client, extension):
    response = client.post("/api/scan", data={
        "file": (BytesIO(b"Subject: Plans\n\nThursday meeting."), f"file.{extension}"),
    })
    saved = client.get(f"/api/history/{response.get_json()['scan_id']}").get_json()
    assert saved["input_type"] == extension.upper()
    assert saved["indicators"] == []


def test_invalid_input_creates_no_scan(client):
    assert client.post("/api/scan", json={"text": " "}).status_code == 400
    assert client.post("/api/scan", json={"text": "Subject:"}).status_code == 422
    assert client.get("/api/stats").get_json()["total_scans"] == 0


def test_database_rejects_orphans_duplicate_rules_and_invalid_scores(app, client):
    saved = submit(client)
    engine = app.extensions["database"]
    for scan_id in (saved["scan_id"], saved["scan_id"] + 1):
        with pytest.raises(IntegrityError), Session(engine) as session, session.begin():
            session.add(Indicator(
                scan_id=scan_id, rule_id=Rule.URGENT.name, category=Rule.URGENT.category,
                description=repository.DESCRIPTIONS[Rule.URGENT], points=Rule.URGENT.points,
            ))
    with pytest.raises(IntegrityError), Session(engine) as session, session.begin():
        session.add(Scan(input_type="Text", risk_score=101, risk_level="Critical", processing_time_ms=1))
    assert client.get("/api/stats").get_json()["total_scans"] == 1


@pytest.mark.parametrize("scan_id", ["1", "0", "-1", "missing", "99999999999999999999999"])
def test_missing_scan(client, scan_id):
    response = client.get("/api/history/" + scan_id)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "scan_not_found"


def test_newest_first_and_stable_pagination(client):
    ids = [submit(client)["scan_id"] for _ in range(5)]
    assert len(set(ids)) == 5
    seen = []
    for page in range(1, 5):
        result = client.get(f"/api/history?page={page}&per_page=2").get_json()
        assert result["total"] == 5
        assert result["page"] == page and result["per_page"] == 2
        assert len(result["scans"]) <= 2
        seen.extend(row["id"] for row in result["scans"])
    assert seen == ids[::-1]


@pytest.mark.parametrize("query", [
    "page=0", "page=-1", "page=1.5", "page=1000001", "page=1&page=2", "per_page=0",
    "per_page=51", "per_page=large", "per_page=", "other=1",
])
def test_pagination_bounds(client, query):
    response = client.get("/api/history?" + query)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_pagination"


def test_aggregate_statistics(client):
    scans = [
        submit(client, "Notes for the team."),
        submit(client),
        submit(client, "From: team@acne.example\n\nAct now!"),
        submit(client, "From: team@acne.example\n\nUrgent! Enter your password. "
                       '<a href="https://192.0.2.2">example.org</a>'),
    ]
    result = client.get("/api/stats").get_json()
    assert result["total_scans"] == 4
    assert result["risk_counts"] == {"Low": 1, "Medium": 1, "High": 1, "Critical": 1}
    average = sum(item["duration_ms"] for item in scans) / len(scans)
    assert result["average_processing_time_ms"] == pytest.approx(average, abs=0.00051)


def test_second_indicator_failure_rolls_back_entire_scan(app, client, caplog):
    original = submit(client, "Normal notes.")
    engine = app.extensions["database"]
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TRIGGER fail_second BEFORE INSERT ON indicators
            WHEN NEW.rule_id = 'PASSWORD'
            BEGIN SELECT RAISE(ABORT, 'private-database-error'); END
        """)
    response = client.post("/api/scan", json={"text": "Urgent! Enter your password."})
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "save_failed"
    assert "scan_id" not in response.get_json()
    assert "private-database-error" not in response.get_data(as_text=True) + caplog.text
    with Session(engine) as session:
        assert session.scalars(select(Scan.id)).all() == [original["scan_id"]]
        assert session.scalars(select(Indicator.id)).all() == []


def test_repeatable_init_and_restart(app, client):
    saved = submit(client)
    app.extensions["database"].dispose()
    restarted = create_app({"TESTING": True, "DATABASE_URL": app.config["DATABASE_URL"]})
    try:
        assert restarted.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
        other = restarted.test_client()
        record = other.get(f"/api/history/{saved['scan_id']}").get_json()
        assert len(record["indicators"]) == 2
        assert submit(other)["scan_id"] != saved["scan_id"]
    finally:
        restarted.extensions["database"].dispose()


def test_data_minimization(app, client, database_path, caplog):
    raw = b"""From: PrivateSender <unique-user@acne.example>
Subject: SensitiveSubject
Content-Type: multipart/mixed; boundary=privacy

--privacy
Content-Type: text/plain

Urgent! Send your password. SecretBody https://192.0.2.20/private-path
--privacy
Content-Disposition: attachment; filename="private-attachment.exe"
Content-Type: application/octet-stream

SensitivePayload
--privacy--
"""
    result = client.post("/api/scan", data={"file": (BytesIO(raw), "private-upload.eml")})
    assert result.status_code == 200
    engine = app.extensions["database"]
    assert set(inspect(engine).get_table_names()) == {"scans", "indicators"}
    with Session(engine) as session:
        findings = session.scalars(select(Indicator)).all()
        assert len(findings) == 5
        for item in findings:
            assert item.description == repository.DESCRIPTIONS[Rule[item.rule_id]]
    detail = client.get(f"/api/history/{result.get_json()['scan_id']}").get_data(as_text=True)
    stored = database_path.read_bytes() + detail.encode() + caplog.text.encode()
    for token in (b"PrivateSender", b"unique-user", b"acne.example", b"SensitiveSubject",
                  b"SecretBody", b"192.0.2.20", b"private-path", b"private-attachment",
                  b"private-upload", b"SensitivePayload"):
        assert token not in stored


def test_only_rule_catalog_text_can_be_persisted(client, monkeypatch):
    from app.detector import scan_email

    assessment = scan_email("Urgent!")
    assessment["indicators"][0].update(category="private-token", explanation="private-token")
    assessment["warnings"] = ["private-token"]
    monkeypatch.setattr("app.api.scan_email", lambda data: assessment)
    saved = submit(client)
    assert "private-token" not in client.get(f"/api/history/{saved['scan_id']}").get_data(as_text=True)
    assert set(repository.DESCRIPTIONS) == set(Rule)


@pytest.mark.parametrize("scheme", ["postgresql", "postgresql+psycopg"])
def test_postgres_dialect_and_outage_without_network(monkeypatch, caplog, scheme):
    url = f"{scheme}://db.invalid/demo?application_name=private-marker"
    monkeypatch.setenv("DATABASE_URL", url)
    app = create_app({"TESTING": True})
    engine = app.extensions["database"]

    @event.listens_for(engine, "do_connect")
    def offline(*args):
        raise OperationalError("unavailable", {}, RuntimeError(url))

    try:
        assert engine.dialect.name == "postgresql" and engine.dialect.driver == "psycopg"
        for table in Base.metadata.sorted_tables:
            assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=engine.dialect))
        client = app.test_client()
        responses = [
            client.get("/api/history"), client.get("/api/history/1"), client.get("/api/stats"),
            client.post("/api/scan", json={"text": "Urgent!"}),
        ]
        for response in responses:
            assert response.status_code == 503 and response.is_json
            assert "private-marker" not in response.get_data(as_text=True)
        initialization = app.test_cli_runner().invoke(args=["init-db"])
        assert initialization.exit_code != 0
        assert "private-marker" not in initialization.output + caplog.text
        assert client.get("/health").status_code == 200
    finally:
        engine.dispose()


@pytest.mark.parametrize("value", ["", "invalid-private-marker", "postgresql://db.invalid:bad-port/demo"])
def test_invalid_configuration_does_not_fall_back(monkeypatch, value):
    monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(RuntimeError, match="Invalid database configuration") as error:
        create_app()
    assert "private-marker" not in str(error.value)
