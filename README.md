# AI Agent Execution Management & Recovery System

Implementation of the **AI Agent Execution Management & Recovery System** as
specified by `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`.

> **v1.3 is the single authoritative specification.** The v1.0, v1.1
> (`..._REVISED.docx`) and v1.2 documents in this directory are historical
> inputs only and are not requirements.

## Current status (2026-12-18)

- **Documentation baseline only.** No implementation code, schema, contracts or
  tests exist yet.
- Phase 1 repository audit: **greenfield** — the only pre-existing files were
  the four specification documents.
- Phase 2 architecture and 12 ADRs are recorded in `docs/`.
- Phase 3 Tier 1 backlog is drafted in `docs/implementation/tier-1-backlog.md`.
- Tier 1 has **not** started: no issue is opened for implementation until the
  backlog is reviewed. **No Tier 2 work may start until every Tier 1 exit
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
