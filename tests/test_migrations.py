"""Migration runner and schema-init tests (real PostgreSQL, test DB only)."""

from __future__ import annotations

import threading

import psycopg
import pytest

from engine.migrations import (
    MIGRATIONS_DIR,
    MigrationError,
    apply_migrations,
    discover_migrations,
    main,
    migration_status,
)

EXPECTED_TABLES = {
    "schema_migrations",
    "pipeline_definitions",
    "execution_runs",
    "execution_steps",
    "execution_attempts",
    "execution_checkpoints",
    "execution_events",
    "fault_plans",
    "mock_tool_effects",
}


def _tables(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
        ).fetchall()
    return {row[0] for row in rows}


def test_fresh_database_gets_full_schema(empty_db: str) -> None:
    applied = apply_migrations(empty_db)
    assert applied == ["0001_initial_schema"]
    assert _tables(empty_db) == EXPECTED_TABLES

    with psycopg.connect(empty_db) as conn:
        columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'execution_steps'"
            ).fetchall()
        }
        checkpoints_not_null = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'execution_checkpoints' "
                "AND is_nullable = 'NO'"
            ).fetchall()
        }
    assert "primary_idempotency_key" not in columns
    assert {"step_key", "step_order"} <= checkpoints_not_null


def test_repeat_apply_is_noop_and_checksum_tracked(empty_db: str) -> None:
    assert apply_migrations(empty_db) == ["0001_initial_schema"]
    with psycopg.connect(empty_db) as conn:
        applied_at = conn.execute(
            "SELECT version, checksum, applied_at FROM schema_migrations"
        ).fetchall()
    assert len(applied_at) == 1
    assert applied_at[0][0] == "0001_initial_schema"
    assert len(applied_at[0][1]) == 64

    assert apply_migrations(empty_db) == []
    with psycopg.connect(empty_db) as conn:
        again = conn.execute(
            "SELECT version, checksum, applied_at FROM schema_migrations"
        ).fetchall()
    assert again == applied_at


def test_modified_applied_migration_is_rejected(empty_db: str, tmp_path) -> None:
    path = tmp_path / "0001_probe.sql"
    path.write_text("CREATE TABLE probe_a (id INTEGER);", encoding="utf-8")
    assert apply_migrations(empty_db, tmp_path) == ["0001_probe"]

    path.write_text("CREATE TABLE probe_a (id BIGINT);", encoding="utf-8")
    with pytest.raises(MigrationError, match="modified after being applied"):
        apply_migrations(empty_db, tmp_path)
    assert _tables(empty_db) == {"schema_migrations", "probe_a"}


def test_failing_migration_rolls_back_and_can_be_resumed(empty_db: str, tmp_path) -> None:
    good = tmp_path / "0001_good.sql"
    bad = tmp_path / "0002_second.sql"
    good.write_text("CREATE TABLE first_table (id INTEGER);", encoding="utf-8")
    bad.write_text(
        "CREATE TABLE second_table (id INTEGER);\n"
        "CREATE TABLE second_table (id INTEGER);\n",
        encoding="utf-8",
    )

    with pytest.raises(MigrationError, match="0002_second failed and was rolled back"):
        apply_migrations(empty_db, tmp_path)

    assert _tables(empty_db) == {"schema_migrations", "first_table"}
    with psycopg.connect(empty_db) as conn:
        versions = [
            row[0]
            for row in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
    assert versions == ["0001_good"]

    bad.write_text("CREATE TABLE second_table (id INTEGER);", encoding="utf-8")
    assert apply_migrations(empty_db, tmp_path) == ["0002_second"]
    assert _tables(empty_db) == {"schema_migrations", "first_table", "second_table"}


def test_status_reports_pending_and_applied(empty_db: str, tmp_path) -> None:
    a = tmp_path / "0001_a.sql"
    b = tmp_path / "0002_b.sql"
    a.write_text("CREATE TABLE a_table (id INTEGER);", encoding="utf-8")
    b.write_text("CREATE TABLE b_table (id INTEGER);", encoding="utf-8")

    assert migration_status(empty_db, tmp_path) == [("0001_a", False), ("0002_b", False)]
    apply_migrations(empty_db, tmp_path)
    assert migration_status(empty_db, tmp_path) == [("0001_a", True), ("0002_b", True)]


def test_concurrent_applies_are_serialized_by_advisory_lock(empty_db: str, tmp_path) -> None:
    migration = tmp_path / "0001_lock_probe.sql"
    migration.write_text(
        "SELECT pg_sleep(0.3);\nCREATE TABLE lock_probe (id INTEGER);",
        encoding="utf-8",
    )
    barrier = threading.Barrier(2)
    results: list[list[str]] = []
    errors: list[BaseException] = []

    def run() -> None:
        barrier.wait(timeout=5)
        try:
            results.append(apply_migrations(empty_db, tmp_path))
        except BaseException as exc:  # pragma: no cover - failure diagnostics
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert not errors
    assert sorted(results) == [[], ["0001_lock_probe"]]
    with psycopg.connect(empty_db) as conn:
        assert conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 1
        assert conn.execute("SELECT to_regclass('public.lock_probe')").fetchone()[0]


def test_invalid_migration_filename_is_rejected(tmp_path) -> None:
    (tmp_path / "001_short.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError, match="invalid migration filename"):
        discover_migrations(tmp_path)


def test_committed_migrations_directory_is_valid() -> None:
    versions = [migration.version for migration in discover_migrations(MIGRATIONS_DIR)]
    assert versions == ["0001_initial_schema"]


def test_cli_prints_target_database_before_applying(empty_db: str, capsys) -> None:
    assert main(["--database-url", empty_db]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Target database: agent_execution_test"
    assert lines[1] == "applied 0001_initial_schema"


def test_cli_requires_explicit_database_url_not_env_fallback(monkeypatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/agent_execution_dev"
    )
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
