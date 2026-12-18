"""Per-application engine configuration and explicit schema initialization."""

import os
from pathlib import Path

import click
from sqlalchemy import URL, create_engine, event, make_url
from sqlalchemy.exc import SQLAlchemyError

from .models import Base

POSTGRES_DRIVERS = {"postgres", "postgresql", "postgresql+psycopg"}


def _engine(url, *, production):
    try:
        parsed = make_url(url)
        options = {}
        if production and (
            parsed.drivername not in POSTGRES_DRIVERS
            or not (parsed.host or "").strip()
            or not (parsed.database or "").strip()
            or (parsed.port is not None and not 1 <= parsed.port <= 65535)
        ):
            raise ValueError()
        if parsed.drivername in POSTGRES_DRIVERS:
            parsed = parsed.set(drivername="postgresql+psycopg")
            options["connect_timeout"] = 5
        elif parsed.drivername != "sqlite":
            raise ValueError()
        engine = create_engine(
            parsed, connect_args=options, pool_pre_ping=True, hide_parameters=True
        )
    except (SQLAlchemyError, ValueError, TypeError, ImportError):
        # Configuration errors can contain the original URL.
        if production:
            raise RuntimeError(
                "Production requires a valid PostgreSQL DATABASE_URL with a host and database name."
            ) from None
        raise RuntimeError("Invalid database configuration or missing driver.") from None

    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


def configure_database(app):
    mode = app.config.get("APP_ENV", os.environ.get("APP_ENV", "development")).strip().lower()
    if mode not in {"development", "production"}:
        raise RuntimeError("APP_ENV must be development or production.")
    url = app.config.get("DATABASE_URL", os.environ.get("DATABASE_URL"))
    if url is None and mode == "development":
        directory = Path(app.instance_path)
        directory.mkdir(parents=True, exist_ok=True)
        url = URL.create("sqlite", database=str(directory / "scans.sqlite3"))
    engine = _engine(url, production=mode == "production")
    app.extensions["database"] = engine

    @app.cli.command("init-db")
    def init_db():
        """Create missing tables and indexes without deleting existing scans."""
        try:
            Base.metadata.create_all(engine)
        except SQLAlchemyError:
            raise click.ClickException("Database initialization failed. Check connectivity and permissions.") from None
        click.echo("Scan history schema is ready.")
