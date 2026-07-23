"""Shared pytest fixtures.

`db_engine` isolates the `@pytest.mark.db` suite from the shared dev
database: it targets a dedicated `rtb_test` database (created + migrated
on first use) instead of the `rtb` database the CLI ingest tools write to.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.db.session import get_engine

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_DEV_URL = "postgresql+psycopg://rtb:rtb@localhost:5432/rtb"


def _with_db(url: str, db_name: str) -> str:
    """Return `url` with its database name replaced by `db_name`."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db_name}", parts.query, parts.fragment))


def _derive_test_url(base_url: str) -> str:
    return _with_db(base_url, "rtb_test")


def _ensure_database_exists(base_url: str, test_db_name: str) -> None:
    """CREATE DATABASE `test_db_name` if it doesn't exist yet, connecting to
    a maintenance database with autocommit (CREATE DATABASE can't run inside
    a transaction). Tries the server's `postgres` maintenance DB first, then
    falls back to the dev `rtb` DB itself (always present per docker-compose)
    if `postgres` isn't reachable."""
    for maintenance_db in ("postgres", urlsplit(base_url).path.lstrip("/") or "rtb"):
        maintenance_url = _with_db(base_url, maintenance_db)
        engine = create_engine(maintenance_url, isolation_level="AUTOCOMMIT")
        try:
            with engine.connect() as conn:
                exists = conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": test_db_name},
                ).scalar()
                if not exists:
                    conn.execute(text(f'CREATE DATABASE "{test_db_name}"'))
            return
        except OperationalError:
            continue
        finally:
            engine.dispose()
    raise RuntimeError(
        f"Could not reach a maintenance database to create {test_db_name!r}"
    )


@pytest.fixture(scope="session")
def db_engine():
    base_url = os.environ.get("DATABASE_URL", _DEFAULT_DEV_URL)
    test_url = os.environ.get("DATABASE_URL_TEST") or _derive_test_url(base_url)
    test_db_name = urlsplit(test_url).path.lstrip("/")

    _ensure_database_exists(base_url, test_db_name)

    subprocess.run(
        ["alembic", "upgrade", "head"],
        env={**os.environ, "DATABASE_URL": test_url},
        cwd=_PROJECT_ROOT,
        check=True,
    )

    # app.db.session.get_engine() is called with no args from inside
    # UKPack.grid()/queue() (and the ingest CLIs). To make those hit
    # rtb_test too, point DATABASE_URL at the test DB for the rest of this
    # process and drop the cached engine (fix 1's lru_cache) so the next
    # get_engine() call picks up the new URL. Crude — a process-wide env
    # mutation — but effective and scoped to the pytest process.
    original_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_url
    get_engine.cache_clear()

    engine = create_engine(test_url)
    try:
        yield engine
    finally:
        engine.dispose()
        if original_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = original_url
        get_engine.cache_clear()
