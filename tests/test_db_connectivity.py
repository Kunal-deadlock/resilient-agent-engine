"""Read-only PostgreSQL connectivity smoke test.

Safety rules enforced here:
- Only ``TEST_DATABASE_URL`` is used (never ``DATABASE_URL``).
- The URL host must be a loopback address.
- The target database must be ``agent_execution_test``.
- Only read-only queries are executed.
"""

from __future__ import annotations

import os

import psycopg
import pytest

from tests.db_guard import (
    REQUIRED_DATABASE,
    require_test_database_url,
    validate_test_database_url,
)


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
        validate_test_database_url(url)


def test_guard_never_falls_back_to_database_url(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/agent_execution_dev"
    )
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL must be set"):
        require_test_database_url()


def test_live_read_only_connectivity():
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    validate_test_database_url(url)

    with psycopg.connect(url, connect_timeout=5) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), 1")
            database, one = cur.fetchone()

    assert database == REQUIRED_DATABASE
    assert one == 1
