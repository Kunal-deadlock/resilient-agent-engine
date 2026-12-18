# ADR-012: Local PostgreSQL without Docker

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §15 (recommended PostgreSQL + Docker Compose), environment audit; replaces reliance on Docker for development/CI

## Context

Environment audit (2026-12-18): Docker Desktop is not installed
(`C:\Program Files\Docker\Docker\Docker Desktop.exe` absent), the daemon pipe
is missing, and WSL2 has no distribution installed. Docker cannot run on this
machine. PostgreSQL, however, is installed natively:

- **PostgreSQL 18.7** running on `127.0.0.1:5432`, data directory
  `D:/new/data`; passwordless (trust) login as `postgres` works from local
  psql. It already hosts `credvault` and `credvault_test` — these must never be
  touched.
- **PostgreSQL 17.12** service on port `5433` (password required); binaries at
  `C:\Program Files\PostgreSQL\17\bin` (`psql.exe`, `initdb.exe`, `pg_ctl.exe`)
  are not on PATH.

The specification lists Docker Compose as a recommended packaging choice, not
a correctness requirement; correctness depends on PostgreSQL features
(transactions, `FOR UPDATE SKIP LOCKED`, `TIMESTAMPTZ`).

## Decision

1. **No Docker in the Tier 1 development or test path.**
2. Local/asynchronous dev uses dedicated databases on the native PostgreSQL
   18.7 instance: `agent_execution_dev` and `agent_execution_test`, configured
   via `DATABASE_URL` / `TEST_DATABASE_URL` (e.g.
   `postgresql+psycopg://postgres@127.0.0.1:5432/agent_execution_test`).
   Tests must never connect to other databases on that server.
3. For hermetic runs, `scripts/pg-ephemeral.ps1` may create an isolated
   cluster with `C:\Program Files\PostgreSQL\17\bin\initdb.exe -A trust -U postgres`
   in a gitignored `.pgdata/` directory on a non-default port (e.g. 55432), and
   stop/remove it afterwards. Scripts use full binary paths or prepend the
   PG17 bin directory to PATH locally.
4. **CI** (when GitHub hosting is enabled) uses a GitHub Actions
   `services: postgres` container on the Linux runner; this does not require
   Docker on the developer machine and is Tier 2/CI setup, not a Tier 1 gate.
5. `docker-compose.yml` for Postgres and app services remains a **Tier 2**
   deliverable for teammates/submission; it is not required for Tier 1 or the
   Tier 1 exit gate.
6. Tests must be reproducible against any `TEST_DATABASE_URL` Postgres 17/18;
   they create/reset their own schema (per-test database or Alembic
   upgrade/downgrade + truncation) and read no state from unrelated databases.
7. GitHub repository creation/push is deferred; no CI result is claimed until
   the workflow actually runs on a remote.

## Consequences

- Tier 1 tests run locally with installed Postgres; no Docker prerequisite.
- Connection strings live in `.env` (gitignored) with `.env.example` committed.
- Docs record that Docker Compose is supplied in Tier 2 and unverified locally.
- On another developer's machine Docker may be used instead, via the same
  `TEST_DATABASE_URL` interface.

## Alternatives considered

- Fix Docker/WSL first: rejected — outside project control and unnecessary.
- Embedded SQLite: rejected — lacks `FOR UPDATE SKIP LOCKED`, server-side
  concurrency semantics needed to prove the claim protocol.
- Cloud Postgres: rejected — network dependency, credentials, and poor fit for
  hermetic chaos tests.
