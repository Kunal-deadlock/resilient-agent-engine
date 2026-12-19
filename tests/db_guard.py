"""Safety guard for tests that use the dedicated test database.

Rules:
- Only ``TEST_DATABASE_URL`` is read (never ``DATABASE_URL``).
- The URL host must be a loopback address.
- The database name must be exactly ``agent_execution_test``.
- Destructive helpers re-check ``current_database()`` on the live connection
  before touching the ``public`` schema.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import psycopg

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
REQUIRED_DATABASE = "agent_execution_test"


def validate_test_database_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("postgresql", "postgres"):
        raise ValueError("TEST_DATABASE_URL must use postgresql:// scheme")
    if parts.hostname not in LOOPBACK_HOSTS:
        raise ValueError(
            f"TEST_DATABASE_URL host must be loopback, got {parts.hostname!r}"
        )
    database = parts.path.lstrip("/")
    if database != REQUIRED_DATABASE:
        raise ValueError(
            f"TEST_DATABASE_URL database must be {REQUIRED_DATABASE!r}, got {database!r}"
        )
    return url


def require_test_database_url() -> str:
    raw = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw:
        raise RuntimeError(
            "TEST_DATABASE_URL must be set; DATABASE_URL is never used as a fallback"
        )
    return validate_test_database_url(raw)


def reset_test_schema(url: str) -> None:
    """Drop and recreate public schema in the validated test database only."""
    validated = validate_test_database_url(url)
    with psycopg.connect(validated, connect_timeout=10, autocommit=True) as conn:
        database = conn.execute("SELECT current_database()").fetchone()[0]
        if database != REQUIRED_DATABASE:
            raise RuntimeError(
                f"refusing destructive reset: connected to {database!r}, "
                f"expected {REQUIRED_DATABASE!r}"
            )
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
