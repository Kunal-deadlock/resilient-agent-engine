# AI Agent Execution Management & Recovery System

Implementation of the **AI Agent Execution Management & Recovery System** as
specified by `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`.

> **v1.3 is the single authoritative specification.** The v1.0, v1.1
> (`..._REVISED.docx`) and v1.2 documents in this directory are historical
> inputs only and are not requirements.

## Current status

- **T1-00 development foundation:** `uv` Python 3.12 project, validated
  environment settings (`engine/config.py`), pytest configuration, and a
  read-only PostgreSQL connectivity smoke test. No execution engine, schema,
  migrations, API, or frontend exists yet.
- Phase 1 repository audit: **greenfield at audit time**; findings committed
  under `docs/audit/`.
- Phase 2 architecture and 12 ADRs are recorded in `docs/`.
- Phase 3 Tier 1 backlog is drafted in `docs/implementation/tier-1-backlog.md`;
  T1-01 has not started. **No Tier 2 work may start until every Tier 1 exit
  criterion passes with executed test evidence** (see
  `docs/implementation/tier-boundaries.md`).

## Documentation map

| Document | Purpose |
|---|---|
| `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx` | Authoritative specification (source of truth) |
| `docs/architecture.md` | System architecture, component boundaries, state machines, transaction/fencing rules, tier gates |
| `docs/adr/` | Architecture Decision Records ADR-001 … ADR-012 |
| `docs/implementation/requirement-matrix.md` | v1.3 requirement → implementation status (all "None" at audit) → required evidence → tier |
| `docs/implementation/tier-1-backlog.md` | Ordered Tier 1 issues T1-00 … T1-15 and TC-15 |
| `docs/implementation/tier-boundaries.md` | Tier 1 / 2 / 3 scope, gate rules, Tier 1 exit checklist (separate from §18) |

## Stack & local environment

- Python 3.12 (managed via `uv`), FastAPI, SQLAlchemy, Alembic, PostgreSQL 17+,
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
uv run pytest tests/test_config.py -v
$env:TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:5432/agent_execution_test"
uv run pytest -v
```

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
