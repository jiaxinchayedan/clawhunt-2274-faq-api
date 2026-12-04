"""Test harness: real PostgreSQL, real Alembic migration, fakeredis for the
Redis protocol (the production de-duplicator is the same code path)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import pytest

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_2274_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.pop("REDIS_URL", None)

ROOT = Path(__file__).resolve().parents[1]


def _ensure_database() -> None:
    import psycopg

    parts = urlsplit(TEST_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"))
    database = parts.path.lstrip("/")
    admin_dsn = f"postgresql://{parts.username}:{parts.password}@{parts.hostname}:{parts.port or 5432}/postgres"
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{database}"')


@pytest.fixture(scope="session")
def database() -> None:
    _ensure_database()
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_db(database):
    from sqlalchemy import text

    from app.db import engine

    with engine.begin() as conn:
        conn.execute(text("TRUNCATE faq_feedback, faq_view_daily, alert_logs, faq_items CASCADE"))
    yield


@pytest.fixture
def seeded(clean_db) -> int:
    from scripts.load_fixtures import load_fixtures

    return load_fixtures(with_views=False)


@pytest.fixture
def client(seeded):
    import fakeredis
    from fastapi.testclient import TestClient

    from app.main import app
    from app.mini.faq.views import RedisViewDeduper

    app.state.view_deduper = RedisViewDeduper(fakeredis.FakeRedis(decode_responses=True), 600)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def freeze(monkeypatch):
    from app import clock

    state = {"now": datetime(2026, 12, 4, 2, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(clock, "now_utc", lambda: state["now"])

    def advance(seconds: int) -> datetime:
        state["now"] = state["now"] + timedelta(seconds=seconds)
        return state["now"]

    return advance
