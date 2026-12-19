# Requirement-to-Implementation Matrix

Source of truth: `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`
(v1.3). Historical versions (v1.0, v1.1 `_REVISED`, v1.2) are not requirements.

## Current implementation status (2026-12-20)

The Phase 1 audit baseline below is retained as a historical snapshot. Work
completed since that snapshot:

- **T1-00 foundation:** `uv` Python 3.12 project, settings loader
  (`engine/config.py`), `.env.example`, pytest configuration, test DB safety
  guard, and configuration tests. **Implemented and tested in the working tree,
  but not yet committed** in the baseline commit.
- **T1-01 schema and migrations:** plain-SQL schema
  (`migrations/0001_initial_schema.sql`) and `psycopg` migration runner
  (`engine/migrations.py`, ADR-013), with connectivity/constraint/migration
  tests. **Committed in `6f9f27c`.**
- **Verified evidence:** `29 passed, 45 skipped` without
  `TEST_DATABASE_URL`; `74 passed` with the validated
  `agent_execution_test` database.
- **Not started:** Graphify architecture analysis and T1-02 onward.

T1-00/T1-01 provide infrastructure and schema only; they do **not** complete any
functional or non-functional requirement row by themselves. Affected rows have
the following partial progress:

| Requirement area | Current status | Verified evidence | Still required |
|---|---|---|---|
| NFR-09 — Portability / environment settings | **PARTIAL** (T1-00) | `engine/config.py`, `.env.example`, `tests/test_config.py`; config tests pass | T1-00 baseline commit; clean-checkout reproducibility and remaining Tier 1 work (T1-15/E9) |
| FR-02 — Checkpoint persistence | **PARTIAL — schema only** | `execution_checkpoints` table, constraints, indexes, schema tests | Atomic success transaction, sequence allocation, restore/continuation logic (T1-05) |
| FR-03 — Run/step/attempt lifecycle states | **PARTIAL — schema only** | Status columns and CHECK constraints on runs, steps, attempts | Enums, transition enforcement, and state-writing operations (T1-02/T1-03/T1-05) |
| FR-07, §11.1, §16.1 — Fault injection | **PARTIAL — schema only** | `fault_plans` table restricted to the seven v1.3 §11.1 types; schema tests | Registration, gating, deterministic consumption/injection (T1-08) |
| FR-11, NFR-04 — Event/attempt history | **PARTIAL — schema only** | `execution_events` and `execution_attempts` tables and constraints | Event emission for every transition and observability tests (T1-05–T1-11) |
| NFR-01, §7.6 — SYNC durability | **PARTIAL — schema only** | `durability_mode` CHECK restricts persisted runs to `SYNC` | Engine validation/rejection of non-SYNC and synchronous checkpoint transaction (T1-02/T1-05) |
| NFR-02 — Lease/fencing consistency | **PARTIAL — schema only** | Lease columns, generation counter, lease-pair CHECK, indexes | Normal/recovery claims, heartbeat, fencing-guarded writes, and concurrency tests (T1-04/T1-09) |
| §7.5 — Pipeline version pinning | **PARTIAL — schema only** | Pin/version/hash columns and hash CHECK constraints | Registration immutability, pinned run creation, and resume guard (T1-02/T1-03/T1-09) |
| NFR-05 — Secret handling | **PARTIAL — baseline configuration only** | `.env` ignored; `.env.example` contains no secrets | Structured log/event redaction and sentinel-secret tests (T1-11) |

No FR/NFR row is claimed complete on the basis of a related file existing. The
`Existing` column in the tables below records only the 2026-12-18 audit
baseline, not current status.

## Phase 1 audit baseline (2026-12-18) — historical snapshot

- Repository contents before this docs baseline: four `.docx` files only
  (including the authoritative v1.3); **no code, schema, migrations, proto,
  tests, frontend, CI config, Dockerfile, or git history**.
- No remote inspected: GitHub hosting is deferred ("will push to gh later");
  `gh` CLI is not installed. This matrix covers the local baseline and must be
  re-checked against any remote once one exists.
- **Existing implementation for every requirement below: None.** All rows are
  greenfield work; "Missing" states the gap and planned evidence.

### Environment and toolchain (audit evidence)

| Check | Result |
|---|---|
| OS / shell | Windows, PowerShell (`win32`) |
| Python | system 3.14.0; project target **3.12 via `uv`** (uv 0.13.6) |
| Package/runtime tooling | node 24.21, npm 11.19, git 2.51; pytest 8.3.4, alembic 1.14.1 available via uv |
| Docker | **unusable**: no Docker Desktop install (`C:\Program Files\Docker\Docker\Docker Desktop.exe` absent), daemon pipe missing, WSL2 kernel present but no distro. Not required for Tier 1 (ADR-012). |
| PostgreSQL | **native, running**: PG 18.7 on `127.0.0.1:5432` (data dir `D:/new/data`, trust auth for `postgres`); PG 17.12 service on `:5433` (password required); binaries `C:\Program Files\PostgreSQL\17\bin` (`psql.exe`, `initdb.exe`, `pg_ctl.exe`), not on PATH. |
| Existing DBs (do not touch) | `credvault`, `credvault_test` on the PG18 instance |
| Planned Tier 1 DBs | `agent_execution_dev`, `agent_execution_test` (or ephemeral PG17 cluster via `initdb -A trust`, port 55432) |
| GitHub / CI | deferred; no remote, no Actions results claimed; CI uses `postgres` service container when enabled (Tier 2 setup) |

---

## 1. Functional requirements

| Ref | Requirement (v1.3) | Existing | Missing / gap | Required evidence | Tier | ADR / deps |
|---|---|---|---|---|---|---|
| FR-01 | Start a resilient multi-step execution and return a unique run identifier | None | Run creation from registered pipeline, validation, UUID, `QUEUED` state, pinned version | Integration test: create run → unique id, steps persisted `PENDING`, run visible via control query | 1 | ADR-006, ADR-008, ADR-009 |
| FR-02 | Persist a checkpoint for each completed step, including enough state to continue | None | Checkpoint table, run-sequence allocation, atomic success transaction | Tests: one ordered checkpoint per completed step; state restorable; no step success without checkpoint | 1 | ADR-004, architecture §5 |
| FR-03 | Track run-level and step-level lifecycle states | None | State enums, transition enforcement, persisted states | Tests: transition table honoured; illegal transitions rejected; states consistent between run/step/attempt | 1 | ADR-004 |
| FR-04 | Retry transient failures using exponential backoff with a max attempt limit | None | Classification, backoff with full jitter, cap, `max_attempts=3`, persisted `next_retry_at` | Tests with deterministic clock/RNG: attempt counts, delays, cap, no early retry after restart | 1 | ADR-004, architecture §7 |
| FR-05 | Invoke configured fallback action when retries exhausted or policy requires | None | Fallback action kind, separate key, fallback budget=1, triggers A/B | Tests TC-04/TC-05: `FALLBACK_SUCCEEDED`, both errors inspectable, no fallback retry after crash (ADR-010) | 1 | ADR-002, ADR-010 |
| FR-06 | Resume interrupted or manually recoverable run by restoring checkpoint | None | Shared atomic claim, reconciliation, resume, scanner | Tests TC-06, TC-07, TC-11, TC-12, chaos report | 1 | ADR-003, ADR-004, ADR-010 |
| FR-07 | Inject controlled failures for recovery testing | None | `fault_plans` table, registration API, worker consumption, gating | Tests: each fault type deterministic; production gate rejects; crash only worker process | 1 | ADR-011 |
| FR-08 | GraphQL mutations and checkpoint query per source brief | None | GraphQL schema/gateway, resolvers over gRPC | Schema + API tests (Tier 2) | 2 | ADR-005, ADR-007, ADR-009 |
| FR-09 | gRPC `RunWithRecovery` / `ResumeRun` returning execution snapshots | None | Proto draft in Tier 1; compiled service + integration tests in Tier 2 | Proto compiles + gRPC integration tests (Tier 2); draft file frozen at Tier 1 exit | 2 (draft in T1-14) | ADR-006, ADR-009 |
| FR-10 | Dashboard: status badges, monitoring, fault injection, manual resume | None | Next.js dashboard: minimum screens per §10.1 + badges §10.2 | Dashboard demo / browser evidence covering required interactions (Tier 2) | 2 (mandatory final) | ADR-007 |
| FR-11 | Maintain event/attempt history for debugging and evaluation | None | `execution_events` + attempts persistence in Tier 1; exposure in API/dashboard Tier 2 | Tier 1: events cover every transition with required fields; Tier 2: history visible via API/UI | 1 (storage), 2 (exposure) | architecture §11, NFR-04 |
| FR-12 | Basic filtering by status and run detail view | None | Dashboard list filter + detail view | UI evidence (Tier 2) | 2 | ADR-007 |

## 2. Non-functional requirements

| Ref | Requirement (v1.3) | Existing | Missing / gap | Required evidence | Tier | Notes |
|---|---|---|---|---|---|---|
| NFR-01 | Durability: checkpoint committed before orchestrator advances | None | SYNC checkpoint transaction; external call outside tx | Crash tests before/after checkpoint commit; committed checkpoint visible, uncommitted success not observable | 1 | ADR-001 |
| NFR-02 | Consistency: atomic lease, monotonic fencing token rejects stale writes | None | Lease columns, generation, guarded writes everywhere | TC-07, TC-12, fencing SQL guard tests (0 rows stops worker) | 1 | ADR-003, ADR-004 |
| NFR-03 | Reliability: retries bounded by max attempts and max delay | None | Budget enforcement, delay cap, Retry-After capped | Tests: max attempts never exceeded; delay ≤ cap; no infinite loop | 1 | architecture §7 |
| NFR-04 | Observability: every run/step transition emits structured event with `run_id`, `step_key`, `status`, timestamp | None | Event table + writers in each transition | Test: each transition produces expected event fields | 1 | FR-11 |
| NFR-05 | Security: no credentials/API keys/sensitive payloads in logs/dashboard output | None | Redaction, safe summaries, no secret storage; `.env` ignored | Review + tests with sentinel secret not appearing in logs/events/responses | 1 (engine), 2 (dashboard) | architecture §11 |
| NFR-06 | Maintainability: separate engine, persistence adapter, policy engine, gRPC service, GraphQL gateway | None | Package boundaries per architecture §3; API layers Tier 2 | Import-boundary checks/review; no persistence logic in handlers (Tier 2) | 1 (engine split), 2 (API split) | architecture §3 |
| NFR-07 | Testability: deterministic clock/backoff controls and fault injection | None | Injectable clock/RNG, persisted fault plans | Tests run with fake clock/RNG, deterministic outcomes | 1 | ADR-011 |
| NFR-08 | Performance: dashboard queries paginated, no all-checkpoint loading by default | None | Cursor/limit pagination; checkpoint payload excluded from list queries | Tier 2 query tests / plan review | 2 | ADR-007 |
| NFR-09 | Portability: local dev config + environment-based settings | None | `.env.example`, settings loader, local Postgres setup (no Docker) | Fresh-checkout setup steps reproduce Tier 1 run | 1 | ADR-012 |

## 3. Cross-cutting v1.3 requirements

| Ref | Requirement | Existing | Gap / required evidence | Tier | Decision |
|---|---|---|---|---|---|
| §6.1/§6.4 | Run/step/attempt state machines, lease fields | None | Enumerated transitions + lease fields; tests for each allowed/disallowed transition | 1 | ADR-004 |
| §7.4 | Stable idempotency key passed to tools | None | Key persisted per attempt; retries/replays reuse; fallback distinct | 1 | ADR-002, TC-15 |
| §7.5 | Pin pipeline version per run | None | Pin version + definition hash at run creation; never re-read latest | 1 | ADR-006 |
| §7.6 | Durability modes | None | Only SYNC accepted; other values rejected predictably; ASYNC documented as limitation | 1 | ADR-001 |
| §7.7 | Unsafe resume incompatibility | None | Engine guard raises `PIPELINE_VERSION_INCOMPATIBLE` leaving run unchanged; full API/UI behaviour and TC-14 in Tier 2 | Engine guard 1; contract/TC-14 **2** | ADR-005, ADR-006 |
| §8.1/§8.3 | Retry defaults, jitter, `Retry-After`, fallback triggers A/B | None | Tests for defaults and trigger paths | 1 | architecture §7 |
| §8.6 | Fencing / stale-worker rejection | None | Guarded write helpers and tests | 1 | ADR-004 |
| §9.1/§9.2 | gRPC/GraphQL service contract and fields | None | Proto draft T1-14; servers/gateway Tier 2 | 2 | ADR-006, ADR-009 |
| §9.3/§9.7 | `resumeExecution` eligibility vs scanner recovery | None | Shared claim resolves circularity; conflict on active lease | 1 | ADR-003 |
| §9.6 | Error model mapping | None | Engine error codes in Tier 1; GraphQL/gRPC mapping Tier 2 incl. `PIPELINE_VERSION_INCOMPATIBLE` | 1 codes / 2 mapping | ADR-005 |
| §10.1/§10.2 | Dashboard screens and badges | None | Tier 2 minimum dashboard; advanced stretch | 2 (mandatory minimum) | ADR-007 |
| §11.1 | Fault injection mechanism | None | Persisted fault plans, env gating, worker-only crash | 1 | ADR-011 |
| §12.4 | Fault suite and proof-of-recovery targets | None | Suite covering crash before/after checkpoint, kill -9, timeouts, malformed, 429+Retry-After, double resume active/expired; chaos run seeded, target 500 runs recorded as target until measured | 1 | backlog T1-12/T1-13 |
| §14.4 | Recovery scanner mandatory | None | Scanner loop calling shared claim + retry-due dispatch | 1 | ADR-003 |
| §16.1 | Fault injection test hooks | None | Same as §11.1 | 1 | ADR-011 |
| §18 | Overall final-acceptance checklist (24 items) | None | Tracked separately; **not** all Tier 1 items. Final claim only after all tiers complete | overall | `tier-boundaries.md` |
| §20 | Comparison benchmark vs alternatives | None | Stretch, Tier 2 after mandatory items | 2 stretch | ADR-007 |

## 4. Test-case traceability

| TC | Scenario (v1.3) | Existing | Tier | Issue / evidence |
|---|---|---|---|---|
| TC-01 | All steps succeed | None | 1 | T1-05/T1-12 |
| TC-02 | Transient timeout on first attempt → retry succeeds | None | 1 | T1-06/T1-12 |
| TC-03 | Permanent invalid input → clear failure, no loop | None | 1 | T1-06/T1-12 |
| TC-04 | Retry budget exhausted; fallback succeeds | None | 1 | T1-07/T1-12 |
| TC-05 | Primary and fallback both fail; both errors inspectable | None | 1 | T1-07/T1-12 |
| TC-06 | Crash after step 2 checkpoint, before step 3 | None | 1 | T1-09/T1-12 |
| TC-07 | Two concurrent resume requests: one lease, no duplicate execution | None | 1 | T1-09/T1-10/T1-12 |
| TC-08 | Fault injection attempted in production rejected | None | 2 (API); engine-level gate pre-check in T1-12 | API test Tier 2; engine rejection T1-08/T1-12 |
| TC-09 | Duplicate start request with same idempotency key | None | 1 | T1-03/T1-12 |
| TC-10 | Malformed tool response → validation error + policy fallback/failure | None | 1 | T1-08/T1-12 |
| TC-11 | Crash after external effect, before checkpoint → stable key prevents duplicate or held for reconciliation | None | 1 | T1-09/T1-12/T1-13 |
| TC-12 | Lease expires; old worker writes rejected by higher token | None | 1 | T1-04/T1-09/T1-12 |
| TC-13 | Service restarts during `next_retry_at` wait; no early retry | None | 1 | T1-06/T1-12 |
| TC-14 | Pipeline definition changes after checkpoints; resume pinned version or fail safely | None | **2** | ADR-006 |
| TC-15 (added) | Idempotency key consistent across retries, replays and fallback | None | 1 | T1-12 (ADR-002) |

## 5. Tier summary

- **Tier 1 (engine proof):** FR-01…07, NFR-01…05 (engine), NFR-06 (engine),
  NFR-07, NFR-09, §6/§7.4–7.6/§8/§9.3/§9.7/§11.1/§12.4/§14.4/§16.1,
  TC-01…07, 09…13, 15 + §12.4 fault suite + seeded chaos report + stale-worker
  proof. FR-11 storage part, FR-09 proto draft only.
- **Tier 2:** FR-08, FR-09 (service), FR-10, FR-12, NFR-08, §7.7 API/UI,
  §9.1/§9.2/§9.6 mapping, TC-08 (API), TC-14, dashboard minimum (mandatory),
  compose/CI. Advanced dashboard, benchmark (§20) = Tier 2 stretch after
  mandatory items.
- **Tier 3:** ASYNC durability (§7.6), `@durable_step` SDK, broader
  integrations.
- **§18** 24-item final acceptance is the overall end checklist, not the
  Tier 1 exit criteria.
