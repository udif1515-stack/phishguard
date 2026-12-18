"""Offline checks of production settings without starting Docker or Gunicorn."""

import logging
from pathlib import Path
import runpy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

import healthcheck
from app import create_app
from app.models import Base

ROOT = Path(__file__).resolve().parents[1]


def test_default_development_database_is_local(database_path, monkeypatch):
    monkeypatch.setattr(Flask, "auto_find_instance_path", lambda self: str(database_path.parent))
    app = create_app()
    engine = app.extensions["database"]
    try:
        assert engine.dialect.name == "sqlite"
        assert Path(engine.url.database) == database_path.parent / "scans.sqlite3"
        assert app.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    finally:
        engine.dispose()


@pytest.mark.parametrize("url", [
    None, "", "sqlite:///:memory:", "mysql://db.invalid/demo", "not-a-url",
    "postgresql://", "postgresql:///demo", "postgresql://db.invalid",
    "postgresql://db.invalid:65536/demo", "postgresql://private-marker@db.invalid:bad/demo",
])
def test_production_rejects_missing_or_wrong_database(monkeypatch, url, caplog):
    monkeypatch.setenv("APP_ENV", "production")
    if url is not None:
        monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(RuntimeError, match="Production requires") as error:
        create_app()
    assert "private-marker" not in str(error.value) + caplog.text


def test_unknown_mode_cannot_enable_sqlite(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prodution")
    with pytest.raises(RuntimeError, match="APP_ENV"):
        create_app()


@pytest.mark.parametrize("scheme", ["postgresql", "postgresql+psycopg"])
def test_production_factory_and_health_do_not_initialize_database(monkeypatch, scheme):
    def unexpected(*args, **kwargs):
        pytest.fail("The factory and process health check must not touch the shared database")

    monkeypatch.setattr(Base.metadata, "create_all", unexpected)
    monkeypatch.setattr("psycopg.connect", unexpected)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", scheme + "://db.invalid/demo?sslmode=verify-full")
    app = create_app()
    engine = app.extensions["database"]
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.query["sslmode"] == "verify-full"
        assert engine.hide_parameters
        assert "init-db" in app.cli.commands
        response = app.test_client().get("/health")
        assert response.status_code == 200 and response.get_json() == {"status": "ok"}
    finally:
        engine.dispose()


@pytest.fixture
def server_settings(monkeypatch):
    for name in ("PORT", "GUNICORN_WORKERS"):
        monkeypatch.delenv(name, raising=False)
    return lambda: runpy.run_path(str(ROOT / "gunicorn.conf.py"))


def test_server_defaults_and_overrides(server_settings, monkeypatch):
    defaults = server_settings()
    assert defaults["bind"] == "0.0.0.0:8000"
    assert defaults["workers"] == 2
    assert defaults["preload_app"] is False
    assert defaults["control_socket_disable"] is True
    assert defaults["accesslog"] == defaults["errorlog"] == "-"
    monkeypatch.setenv("GUNICORN_WORKERS", "3")
    monkeypatch.setenv("PORT", "8101")
    custom = server_settings()
    assert custom["workers"] == 3 and custom["bind"] == "0.0.0.0:8101"


@pytest.mark.parametrize("name, value", [
    ("PORT", "0"), ("PORT", "65536"), ("PORT", "not-a-number"),
    ("GUNICORN_WORKERS", "-1"), ("GUNICORN_WORKERS", "0"), ("GUNICORN_WORKERS", ""),
])
def test_invalid_server_settings(server_settings, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        server_settings()


def test_logs_exclude_request_data_and_exceptions(server_settings):
    settings = server_settings()
    fields = {"t": "time", "p": "<23>", "s": "200", "B": "123", "D": "400"}
    # Only these safe fields may be required by the access log format.
    assert settings["access_log_format"] % fields == "time pid=<23> status=200 bytes=123 duration_us=400"
    logger = logging.Logger("isolated-test-logger")
    settings["on_starting"](SimpleNamespace(log=SimpleNamespace(error_log=logger)))
    for message, exception in [
        ("Invalid request from ip=127.0.0.1: private-marker", None),
        ("Error handling request GET /?private-marker", None),
        ("Worker failed", (ValueError, ValueError("private-marker"), None)),
    ]:
        record = logger.makeRecord(logger.name, logging.ERROR, "", 0, message, (), exception)
        assert logger.filter(record)
        assert "private-marker" not in logging.Formatter().format(record)


@pytest.mark.parametrize("port, status, expected", [
    (None, 200, 0), ("8101", 200, 0), (None, 302, 1), (None, 503, 1), (None, None, 1),
])
def test_health_probe(monkeypatch, port, status, expected):
    monkeypatch.delenv("PORT", raising=False)
    if port:
        monkeypatch.setenv("PORT", port)
    connection = Mock()
    monkeypatch.setattr(healthcheck, "HTTPConnection", connection)
    if status is None:
        connection.return_value.request.side_effect = ConnectionRefusedError()
    else:
        connection.return_value.getresponse.return_value.status = status
    assert healthcheck.main() == expected
    connection.assert_called_once_with("127.0.0.1", int(port or 8000), timeout=3)
    connection.return_value.request.assert_called_once_with("GET", "/health")
    connection.return_value.close.assert_called_once_with()
