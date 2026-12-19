from __future__ import annotations

import os

import pytest

from engine.migrations import apply_migrations
from tests.db_guard import require_test_database_url, reset_test_schema


@pytest.fixture(scope="session")
def test_database_url() -> str:
    if not os.environ.get("TEST_DATABASE_URL", "").strip():
        pytest.skip("TEST_DATABASE_URL is not set")
    return require_test_database_url()


@pytest.fixture
def empty_db(test_database_url: str) -> str:
    reset_test_schema(test_database_url)
    return test_database_url


@pytest.fixture
def migrated_db(empty_db: str) -> str:
    apply_migrations(empty_db)
    return empty_db
