"""Read-only PostgreSQL connectivity smoke test.

Safety rules enforced here:
- Only ``TEST_DATABASE_URL`` is used (never ``DATABASE_URL``).
- The URL host must be a loopback address.
- The target database must be ``agent_execution_test``.
- Only read-only queries are executed.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import psycopg
import pytest

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
REQUIRED_DATABASE = "agent_execution_test"


def _validate_test_url(url: str) -> str:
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


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://postgres@remote.example:5432/agent_execution_test",
        "postgresql://postgres@127.0.0.1:5432/agent_execution_dev",
        "postgresql://postgres@127.0.0.1:5432/credvault_test",
        "mysql://postgres@127.0.0.1:3306/agent_execution_test",
    ],
)
def test_unsafe_test_database_urls_are_rejected(url):
    with pytest.raises(ValueError):
        _validate_test_url(url)


def test_live_read_only_connectivity():
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    _validate_test_url(url)

    with psycopg.connect(url, connect_timeout=5) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), 1")
            database, one = cur.fetchone()

    assert database == REQUIRED_DATABASE
    assert one == 1
