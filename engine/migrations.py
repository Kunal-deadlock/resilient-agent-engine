"""Minimal plain-SQL migration runner (ADR-013).

- Migrations live in ``migrations/NNNN_name.sql`` and run in lexical order.
- A session-level PostgreSQL advisory lock is acquired *before* the tracking
  table is initialised and held for the whole migration run.
- Each migration and its ``schema_migrations`` row commit atomically.
- Already-applied migrations are immutable: a checksum mismatch is an error.

CLI:
    uv run python -m engine.migrations --database-url URL [--status]

The CLI requires an explicit target URL (it never reads ``DATABASE_URL``) and
prints the connected database name before applying or reporting status.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
MIGRATION_NAME = re.compile(r"^(\d{4}_[a-z0-9_]+)\.sql$")
ADVISORY_LOCK_KEY = 741_300_101


class MigrationError(RuntimeError):
    """Raised when a migration cannot be applied safely."""


@dataclass(frozen=True)
class Migration:
    version: str
    path: Path
    checksum: str


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_migrations(migrations_dir: Path | str = MIGRATIONS_DIR) -> list[Migration]:
    directory = Path(migrations_dir)
    if not directory.is_dir():
        raise MigrationError(f"migrations directory not found: {directory}")
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = MIGRATION_NAME.fullmatch(path.name)
        if match is None:
            raise MigrationError(
                f"invalid migration filename {path.name!r}; expected NNNN_snake_name.sql"
            )
        migrations.append(
            Migration(version=match.group(1), path=path, checksum=_checksum(path))
        )
    return migrations


def _applied_versions(conn: psycopg.Connection) -> dict[str, str]:
    row = conn.execute("SELECT to_regclass('public.schema_migrations')").fetchone()
    if row is None or row[0] is None:
        return {}
    rows = conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
    return {version: checksum for version, checksum in rows}


def _ensure_tracking_table(conn: psycopg.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            checksum TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def apply_migrations(
    database_url: str, migrations_dir: Path | str = MIGRATIONS_DIR
) -> list[str]:
    """Apply pending migrations; return versions applied by this call."""
    migrations = discover_migrations(migrations_dir)
    applied_now: list[str] = []
    with psycopg.connect(database_url, connect_timeout=10, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (ADVISORY_LOCK_KEY,))
        try:
            # The advisory lock is held before tracking is initialised.
            _ensure_tracking_table(conn)
            applied = _applied_versions(conn)
            for migration in migrations:
                if migration.version in applied:
                    if applied[migration.version] != migration.checksum:
                        raise MigrationError(
                            f"migration {migration.version} was modified after being applied "
                            f"(recorded checksum {applied[migration.version]}, current {migration.checksum})"
                        )
                    continue
                sql = migration.path.read_text(encoding="utf-8")
                try:
                    with conn.transaction():
                        conn.execute(sql)
                        conn.execute(
                            "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                            (migration.version, migration.checksum),
                        )
                except psycopg.Error as exc:
                    raise MigrationError(
                        f"migration {migration.version} failed and was rolled back: {exc}"
                    ) from exc
                applied_now.append(migration.version)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (ADVISORY_LOCK_KEY,))
    return applied_now


def target_database_name(database_url: str) -> str:
    """Return the database name the URL actually connects to."""
    with psycopg.connect(database_url, connect_timeout=10) as conn:
        row = conn.execute("SELECT current_database()").fetchone()
    if row is None:
        raise MigrationError("could not determine target database name")
    return row[0]


def migration_status(
    database_url: str, migrations_dir: Path | str = MIGRATIONS_DIR
) -> list[tuple[str, bool]]:
    """Return ``(version, is_applied)`` for every migration file in order."""
    migrations = discover_migrations(migrations_dir)
    with psycopg.connect(database_url, connect_timeout=10) as conn:
        applied = _applied_versions(conn)
    return [(m.version, m.version in applied) for m in migrations]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Apply pending SQL migrations.")
    parser.add_argument(
        "--database-url",
        required=True,
        help="PostgreSQL URL (required explicit target; DATABASE_URL is not read)",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show applied/pending migrations without changing anything.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        print(f"Target database: {target_database_name(args.database_url)}")
        if args.status:
            for version, applied in migration_status(args.database_url):
                print(f"{'applied' if applied else 'pending'} {version}")
            return 0
        applied = apply_migrations(args.database_url)
    except MigrationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not applied:
        print("No pending migrations.")
    else:
        for version in applied:
            print(f"applied {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
