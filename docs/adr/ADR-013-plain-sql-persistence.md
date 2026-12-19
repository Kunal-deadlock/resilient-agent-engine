# ADR-013: Plain SQL and psycopg with a minimal migration runner

- **Status:** Accepted
- **Date:** 2026-12-20
- **References:** v1.3 §7.2, §11.1, §17.2; ADR-002, ADR-004, ADR-006, ADR-011
- **Amends:** SQLAlchemy/Alembic mentions in `docs/architecture.md`,
  `docs/implementation/tier-1-backlog.md`, `README.md` and ADR-012

## Context

v1.3 §17.2 mentions SQLAlchemy and Alembic as the Python persistence stack.
Tier 1 needs a small, directly auditable PostgreSQL schema plus a migration
runner that works on the existing native PostgreSQL instance without extra
dependencies. The engine relies on PostgreSQL-specific semantics (partial
indexes, `FOR UPDATE SKIP LOCKED`, fencing predicates, `TIMESTAMPTZ`) and does
not need an ORM mapping layer.

T1-01 approval therefore chose plain SQL + `psycopg` and a minimal custom
migration runner. This is a deliberate deviation from §17.2, recorded here so
the rest of the project documentation stays consistent.

## Decision

1. **No SQLAlchemy, Alembic or ORM.** DDL lives in versioned plain-SQL files
   `migrations/NNNN_snake_name.sql`; data access in later Tier 1 tasks uses
   `psycopg` with explicit SQL.
2. **Minimal migration runner** (`engine/migrations.py`):
   - discovers migrations lexically and rejects malformed filenames;
   - opens a session-level advisory lock (`pg_advisory_lock(741300101)`)
     **before** creating `schema_migrations` and holds it until the run ends;
   - records `(version, checksum, applied_at)` in `schema_migrations`;
     each migration and its tracking row commit in one transaction;
   - refuses already-applied migrations whose file checksum changed;
   - is forward-only (`apply` / `--status`); there are no down-migrations.
     Tests reset only the dedicated test database schema; production-style
     downgrade is out of scope for Tier 1;
   - the CLI requires an explicit `--database-url` (never falls back to
     `DATABASE_URL`) and prints the connected database name before applying or
     reporting status; the runner itself contains no `DROP`, `TRUNCATE` or
     `CREATE SCHEMA`, and migration 0001 is additive only.
3. **Authoritative table/column names** follow v1.3 §7.2 (approved D2):
   - `execution_checkpoints`, `execution_events`, `last_heartbeat_at`,
     `lease_expires_at`;
   - `execution_checkpoints.checkpoint_type` and `.status` are `TEXT NOT NULL`
     with non-empty checks only; no invented CHECK domains;
   - step-success checkpoints require `step_key` and `step_order`;
   - run-level attempt policy is not stored on `execution_runs`; `max_attempts`
     is per `execution_steps` row (default 3), with `fallback_count` limited to
     `0..1` and `attempt_count <= max_attempts`.
4. **No redundant step idempotency column.** `execution_steps` does not carry
   `primary_idempotency_key`. The stored key of record is
   `execution_attempts.idempotency_key` (also copied onto checkpoints); the
   mock ledger is keyed by the same value. The key format is exactly
   `"{run_id}:{step_key}:{action_kind}"` (ADR-002):
   - primary retries/replays reuse the single `PRIMARY` key;
   - fallback uses a distinct `FALLBACK` key;
   - the attempt number is never part of the key.
5. **Pipeline definition immutability is an explicit invariant.** Rows in
   `pipeline_definitions` are insert-only; a changed definition is a new
   `(name, version)` row with a new `definition_hash` (SHA-256 hex of canonical
   JSON). Runs and checkpoints pin `pipeline_version` and
   `pipeline_definition_hash` at creation, and the engine compares them before
   resuming. The initial schema enforces this by convention/history-preserving
   `ON DELETE RESTRICT` FKs. Enforcement in code is scheduled, not deferred
   indefinitely: T1-02 adds canonical hashing and rejects a changed definition
   under an existing `(name, version)`; T1-03 makes `register_pipeline`
   insert-only (no update path) and pins version/hash in `create_run`; T1-09
   performs the resume pin comparison before continuing.
6. **RETRYING dispatch lookup is documented against the schema.** A `RETRYING`
   run names its current step in `execution_runs.current_step_key`; the due
   time is `execution_steps.next_retry_at` on that same step (there is no
   run-level `next_retry_at`). The dispatcher joins run to step on
   `(run_id, step_key = current_step_key)` and requires `steps.status =
   'RETRYING'`, `steps.next_retry_at <= now()` and no active lease before
   claiming through the normal claim path. `idx_execution_steps_due_retry` is a
   partial index on `next_retry_at WHERE status = 'RETRYING' AND next_retry_at
   IS NOT NULL`. The dispatched worker always re-checks the persisted due time
   inside the claim transaction.
7. **Client idempotency scope limitation.** `execution_runs.client_idempotency_key`
   is globally unique when present (multiple `NULL`s allowed). There is no
   tenant/client namespace yet; this is documented as an initial-release
   limitation. Adding a client scope later requires a migration and an ADR.
8. **Fault types are exactly the seven v1.3 §11.1 names**:
   `API_TIMEOUT`, `BAD_TOOL_RESPONSE`, `CONNECTION_RESET`,
   `PROCESS_CRASH_AFTER_CHECKPOINT`, `PROCESS_CRASH_DURING_STEP`,
   `FALLBACK_FAILURE`, `SIDE_EFFECT_COMMIT_GAP`. Mapping an HTTP 429 response
   to a fault-plan type is explicitly **unresolved**; no new fault type is
   invented for it, and ADR-011 is corrected accordingly.
9. **Test database safety.** Test helpers read only `TEST_DATABASE_URL`, never
   fall back to `DATABASE_URL`, require a loopback host and exact database name
   `agent_execution_test`, and re-check `current_database()` on the live
   connection before dropping/recreating the `public` schema.

## Consequences

- Fewer dependencies and less generated machinery; every constraint and index
  is visible in `migrations/0001_initial_schema.sql`.
- Tier 1 repositories write SQL by hand; Tier 2 services can still reuse the
  same schema and runner.
- There is no Alembic-style `downgrade`; schema evolution is forward-only and
  test resets are confined to `agent_execution_test`.
- Some invariants (definition immutability, key formatting, dispatcher
  predicate, guard ownership) are application-enforced in later tasks and are
  documented here plus in schema comments rather than encoded as triggers.
