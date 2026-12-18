from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from sqlalchemy import URL

from app import create_app


@pytest.fixture(autouse=True)
def isolate_database_settings(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture
def database_path():
    root = Path(__file__).resolve().parents[1] / "instance" / "tests"
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as directory:
        yield Path(directory) / "test.sqlite3"


@pytest.fixture
def app(database_path):
    app = create_app({
        "TESTING": True,
        "DATABASE_URL": URL.create("sqlite", database=str(database_path)),
    })
    try:
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code == 0, result.output
        yield app
    finally:
        app.extensions["database"].dispose()


@pytest.fixture
def client(app):
    return app.test_client()
