# AI Agent Execution Management & Recovery System

Implementation of the **AI Agent Execution Management & Recovery System** as
specified by `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`.

> **v1.3 is the single authoritative specification.** The v1.0, v1.1
> (`..._REVISED.docx`) and v1.2 documents in this directory are historical
> inputs only and are not requirements.

## Current status

- **Git baseline state (2026-12-20):** T1-01 is committed in `6f9f27c`.
  The T1-00 foundation files and the remaining baseline documentation (ADRs,
  requirement matrix, specification files, and audit snapshots) are present in
  the working tree but still need their baseline commit.
- **T1-00 development foundation:** `uv` Python 3.12 project, validated
  environment settings (`engine/config.py`), pytest configuration, test DB
  safety guard, and config tests. Implemented and tested; baseline commit
  pending.
- **T1-01 database schema and migrations:** plain-SQL PostgreSQL schema
  (`migrations/0001_initial_schema.sql`) with a minimal `psycopg` migration
  runner (`engine/migrations.py`, ADR-013) and schema/migration tests.
  Committed in `6f9f27c`. No execution engine, worker, API, or frontend exists
  yet.
- Phase 1 repository audit: **greenfield at audit time**; historical findings
  are recorded under `docs/audit/` and are pending the baseline commit.
- Phase 2 architecture and 13 ADRs are recorded in `docs/`.
- Phase 3 Tier 1 backlog is drafted in `docs/implementation/tier-1-backlog.md`;
  T1-02 onward has not started. **No Tier 2 work may start until every Tier 1
  exit criterion passes with executed test evidence** (see
  `docs/implementation/tier-boundaries.md`).

## Documentation map

| Document | Purpose |
|---|---|
| `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx` | Authoritative specification (source of truth) |
| `docs/architecture.md` | System architecture, component boundaries, state machines, transaction/fencing rules, tier gates |
| `docs/adr/` | Architecture Decision Records ADR-001 … ADR-013 |
| `docs/implementation/requirement-matrix.md` | v1.3 requirement → Phase 1 audit baseline and current T1-00/T1-01 status → required evidence → tier |
| `docs/implementation/tier-1-backlog.md` | Ordered Tier 1 issues T1-00 … T1-15 and TC-15 |
| `docs/implementation/tier-boundaries.md` | Tier 1 / 2 / 3 scope, gate rules, Tier 1 exit checklist (separate from §18) |

## Stack & local environment

- Python 3.12 (managed via `uv`), plain SQL + `psycopg` 3 with a minimal
  migration runner (ADR-013; no SQLAlchemy/Alembic/ORM), PostgreSQL 17/18,
  pytest. gRPC server, GraphQL gateway, Next.js dashboard are **Tier 2**.
- **Docker is not usable on the current development machine** (no Docker
  Desktop, daemon unreachable, WSL has no distro). Local Postgres is the
  already-installed native instance; CI uses a GitHub Actions service
  container. See ADR-012 and `docs/architecture.md` §15.
- GitHub hosting is deferred; the repository is local-only for now.

## Local development (Tier 1)

Requires Python 3.12 (pinned in `.python-version`, installed automatically by
`uv`) and the native PostgreSQL 18.7 instance on `127.0.0.1:5432` (no Docker).
Only the dedicated databases `agent_execution_dev` and `agent_execution_test`
are used; never connect to or modify `credvault*` databases, roles, or server
configuration.

```powershell
uv sync
$env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:5432/agent_execution_test"

# Apply/check schema migrations (explicit target required; prints database name)
uv run python -m engine.migrations --database-url $env:TEST_DATABASE_URL
uv run python -m engine.migrations --database-url $env:TEST_DATABASE_URL --status

uv run pytest tests/test_config.py -v
uv run pytest -v
```

- **Test database safety:** tests and fixtures read only
  `TEST_DATABASE_URL` (never fall back to `DATABASE_URL`), require a loopback
  host and database name exactly `agent_execution_test`, and re-check
  `current_database()` before resetting that database's `public` schema. Never
  point `TEST_DATABASE_URL` at `agent_execution_dev` or any other database.
- Migrations are forward-only (no down migrations); each file and its
  `schema_migrations` row commit atomically under a session advisory lock, and
  modifying an already-applied migration is rejected by checksum. The CLI
  requires an explicit `--database-url` (it never falls back to `DATABASE_URL`)
  and prints the connected database name before running; the T1-01 migration
  is additive (`CREATE TABLE`/`CREATE INDEX` only).

- `.env.example` lists every supported environment variable
  (`APP_ENV`, `LOG_LEVEL`, `DATABASE_URL`, `TEST_DATABASE_URL`,
  `RUN_LEASE_TTL_SECONDS`, `RUN_HEARTBEAT_INTERVAL_SECS`,
  `RECOVERY_SCAN_INTERVAL_SECS`, `WORKER_POLL_INTERVAL_SECS`,
  `MAX_ATTEMPTS_DEFAULT`, `BASE_DELAY_SECONDS`, `BACKOFF_MULTIPLIER`,
  `MAX_DELAY_SECONDS`, `FAULT_INJECTION_ENABLED`). Settings are read from the
  process environment; real `.env` files are gitignored and not auto-loaded.
- The live connectivity test is **skipped** when `TEST_DATABASE_URL` is unset.
  When set, it requires a loopback host and database name
  `agent_execution_test`, and executes read-only queries only.
- `FAULT_INJECTION_ENABLED=true` is rejected when `APP_ENV=production`.
- If local PostgreSQL authentication fails, stop; do not change server
  authentication or global configuration.
