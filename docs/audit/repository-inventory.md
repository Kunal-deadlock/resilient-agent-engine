# Repository Inventory — Phase 1 Read-Only Audit

- **Audit date:** 2026-12-18
- **Repository:** `E:\resilient agent engine`
- **Authoritative specification:** `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`
- **Mode:** read-only. No files were modified, deleted, renamed, or overwritten by this audit.

> **Historical Phase 1 audit snapshot (2026-12-18).** This document preserves
> the repository state and findings at audit time and is not a statement of
> current status. Later implementation (T1-00/T1-01) and ADR-013 (plain SQL +
> `psycopg` migration runner) superseded the Alembic/SQLAlchemy recommendations
> below. See `../../README.md` and
> `../implementation/requirement-matrix.md` for current status.

### Historical accuracy notes (added 2026-12-20)

- The audit-time HEAD `df59aba` and single docs-only commit are recorded as
  historical snapshot facts; `df59aba` is not present in the current local
  history and could not be independently verified. Current repository history
  contains the initial commit `6f9f27c`
  (`feat: add T1-01 database schema and migrations`).
- The audit recorded a Graphify preference in `AGENTS.md`; current `AGENTS.md`
  does not contain a `Graphify:` line, and Graphify has not been run.
- Planned-stack references to SQLAlchemy and Alembic were superseded by
  ADR-013's plain-SQL + `psycopg` persistence decision.

## 1. Git state

| Item | Value |
|---|---|
| Branch | `main` |
| HEAD | `df59aba docs: v1.3 baseline audit, architecture, ADRs, tier plan and tier-1 backlog` |
| Remote | None configured |
| Working tree | Clean except one untracked file: `AGENTS.md` |
| History | Single docs-only commit |

Commands used:

```powershell
git -C "E:\resilient agent engine" status --short --branch
git -C "E:\resilient agent engine" log --oneline --decorate -5
Get-ChildItem -LiteralPath "E:\resilient agent engine" -Recurse -File -Force |
  Where-Object { $_.FullName -notmatch '\\\.git\\' }
```

## 2. File inventory

Everything in the repository:

```
.gitignore
AGENTS.md
README.md
AI_Agent_Execution_Management_Project_Documentation.docx
AI_Agent_Execution_Management_Project_Documentation_REVISED.docx
AI_Agent_Execution_Management_Project_Documentation_v1.2.docx
AI_Agent_Execution_Management_Project_Documentation_v1.3.docx
docs/architecture.md
docs/adr/README.md
docs/adr/ADR-001-sync-only-durability.md
docs/adr/ADR-002-idempotency-key-format.md
docs/adr/ADR-003-atomic-recovery-claim.md
docs/adr/ADR-004-run-state-and-lease-transitions.md
docs/adr/ADR-005-unsafe-resume-error-mapping.md
docs/adr/ADR-006-versioning-tier.md
docs/adr/ADR-007-dashboard-minimum-vs-advanced.md
docs/adr/ADR-008-initial-workload.md
docs/adr/ADR-009-contract-and-grpc-placement.md
docs/adr/ADR-010-interrupted-attempt-budget.md
docs/adr/ADR-011-persisted-fault-plans.md
docs/adr/ADR-012-local-postgres-without-docker.md
docs/implementation/requirement-matrix.md
docs/implementation/tier-1-backlog.md
docs/implementation/tier-boundaries.md
```

**4 specification `.docx` files, 20 markdown documents, 1 `.gitignore`.
Zero source, schema, migration, contract, test, script, or build files.**

## 3. Technology stack

| Layer | Present? | Detail |
|---|---|---|
| Target backend stack (planned) | Documented only | Python 3.12 via `uv`, FastAPI, SQLAlchemy, Alembic, PostgreSQL, pytest (`docs/architecture.md`, `docs/implementation/tier-1-backlog.md` T1-00) |
| Backend source | **Absent** | No Python package, no `pyproject.toml`, no `uv.lock`/`requirements.txt` |
| Frontend | **Absent** | No `package.json`, Next.js/React/TypeScript files |
| GraphQL gateway | **Absent** | No schema, resolvers, or gateway code |
| gRPC / protobuf | **Absent** | No `*.proto`, no server, no generated stubs |
| Database models / migrations | **Absent** | No SQLAlchemy models, Alembic config, `versions/`, or SQL |
| Worker / dispatcher / recovery scanner | **Absent** | No process entry points or scheduling code |
| Retry / fallback / checkpoint / idempotency | **Absent** | Documented in `docs/architecture.md` and ADRs only |
| Tests / test config | **Absent** | No `tests/`, `pytest.ini`, `conftest.py`, test dependencies |
| Scripts | **Absent** | No `scripts/` directory or PowerShell/shell scripts |
| CI / containers | **Absent** | No `.github/workflows/`, `Dockerfile`, `docker-compose.yml` |
| Knowledge graph | **Absent** | No `graphify-out/`; graphify preference recorded in `AGENTS.md` but not built |

Pattern scan result (all returned `none`): `pyproject.toml`, `package.json`,
`requirements.txt`, `uv.lock`, `pytest.ini`, `alembic.ini`, `*.proto`, `*.py`,
`*.ts`, `*.tsx`, `*.sql`, `Dockerfile`, `docker-compose.yml`.

## 4. Documentation inventory (design-only)

| Path | Role |
|---|---|
| `README.md` | Project overview, doc map, current docs-only status |
| `AGENTS.md` | Project agent rules; records `Graphify: enabled` (untracked) |
| `docs/architecture.md` | Target architecture, data model, state machines, fencing, transactions, tier gates, local DB |
| `docs/adr/ADR-001…ADR-012` | Binding decisions (SYNC-only, idempotency key, recovery claim, state/lease rules, error mapping, versioning tier, dashboard scope, mock workload, API placement, interrupted attempts, fault plans, local Postgres) |
| `docs/implementation/requirement-matrix.md` | Requirement → status plan (all “None” at audit) |
| `docs/implementation/tier-1-backlog.md` | T1-00…T1-15 + TC-15 backlog |
| `docs/implementation/tier-boundaries.md` | Tier scope, gate rules, Tier 1 exit checklist E1–E9 |

These are plans and decisions; they contain no executable behaviour and no test
evidence.

## 5. Environment facts relevant to the audit

| Check | Result |
|---|---|
| OS / shell | Windows, PowerShell |
| Python (system) | 3.14.0 |
| `uv` | 0.13.6 |
| Node / npm | 24.21 / 11.19 |
| Git | 2.51 |
| Docker | **Unusable**: no Docker Desktop, daemon pipe missing, WSL2 has no distro |
| PostgreSQL | Native PG 18.7 on `127.0.0.1:5432` (trust auth, data dir `D:/new/data`); PG 17.12 service on `:5433` (password required); binaries under `C:\Program Files\PostgreSQL\17\bin` |
| Existing databases (must not be touched) | `credvault`, `credvault_test` on the PG18 instance |
| GitHub / CI | No remote, no `gh` CLI; no CI evidence exists |

## 6. Inventory conclusion

The repository is greenfield for implementation. It contains a documentation
baseline only. There is no frontend, GraphQL gateway, Python backend, database
schema, worker/recovery system, gRPC contract, or test suite to audit for
behaviour. All runtime requirements are therefore `NOT_IMPLEMENTED`; see
`v1.3-requirement-matrix.md`.
