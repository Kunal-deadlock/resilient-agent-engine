# Tier 1 Backlog — Engine Proof

**Gate statement.** Tier 1 proves the execution engine (durable SYNC checkpoints,
retry/fallback, crash recovery, lease/fencing, idempotency, fault injection)
against real PostgreSQL. **No Tier 2 work starts until every Tier 1 exit
criterion in `tier-boundaries.md` passes with executed evidence.** Tier 2 and
Tier 3 issues are intentionally not opened in this document.

Status at 2026-12-20: **T1-01 is committed in `6f9f27c`. T1-00 foundation
files are implemented and tested but still need their baseline commit;
remaining issues are open.** See `requirement-matrix.md` for the historical
audit baseline, current verified evidence, and v1.3 references.

Conventions: every issue lists *Depends on*, *Scope*, *Out of scope*, and
*Exit evidence*. Idempotency test cases TC-01…13 and TC-15 refer to v1.3's test
matrix; TC-15 is added by ADR-002. Test cases are implemented in T1-12 unless
noted, and evidence = committed tests + recorded command output (never a claim
without a run).

---

## T1-00 — Project scaffold and environment configuration

- **Type:** chore · **Depends on:** —
- **Scope:** `uv` project on Python 3.12; package layout from architecture §3
  (`engine/...`, `tests/`, `scripts/`, `contracts/`); settings via env
  (`DATABASE_URL`, `TEST_DATABASE_URL`, `APP_ENV`, `FAULT_INJECTION_ENABLED`,
  lease TTL/heartbeat/scan interval, retry defaults); `.env.example` committed,
  `.env` ignored; pytest configuration; documented Option A on native PG18
  (`agent_execution_dev` / `agent_execution_test`); dev instructions in README.
  No Docker required (ADR-012); the hermetic `scripts/pg-ephemeral.ps1` option
  is deferred.
- **Out of scope:** gRPC/GraphQL/dashboard deps, Docker compose, CI workflow.
- **Exit evidence:** fresh `uv sync` works; `engine` imports; settings load and
  reject invalid values; connectivity smoke test succeeds against
  `TEST_DATABASE_URL` (documented native PG18 option); commands and output
  recorded in the issue.

## T1-01 — Database schema and plain-SQL migrations

- **Type:** feature · **Depends on:** T1-00
- **Scope:** plain SQL schema from architecture §4 in
  `migrations/0001_initial_schema.sql` with the minimal `psycopg` runner in
  `engine/migrations.py` (ADR-013; no SQLAlchemy/Alembic):
  pipeline definitions, runs (lease/generation/resume_count/pin/durability
  CHECK `SYNC`/globally unique nullable `client_idempotency_key`), steps (no
  `primary_idempotency_key`), attempts (action_kind, attempt_number,
  idempotency_key), `execution_checkpoints` (required `step_key`/`step_order`,
  unique `run_id, run_sequence`, TEXT checkpoint_type/status), events,
  `fault_plans` (seven v1.3 §11.1 fault types), `mock_tool_effects`; indexes;
  session advisory lock before tracking table init; checksum guards;
  `TEST_DATABASE_URL`-only safety guard. Invariants (pipeline immutability,
  key format, RETRYING dispatcher lookup via `current_step_key` +
  `execution_steps.next_retry_at`, client-key scope limitation) are documented
  in ADR-013/architecture.
- **Out of scope:** seed data, ORM/domain logic, execution engine, down
  migrations. HTTP 429 fault mapping remains unresolved.
- **Exit evidence:** runner applies migration 0001 to a clean
  `agent_execution_test` database and re-run is a no-op; tampered checksum is
  rejected; failing migration rolls back and resumes; schema tests assert key
  constraints, indexes, fault types and table/column names; recorded output.

## T1-02 — Domain model, errors, policy engine, pipeline registry

- **Type:** feature · **Depends on:** T1-00
- **Scope:** enums (run/step/attempt statuses, action kinds),
  `PipelineDefinition` model, canonical JSON + SHA-256 definition hash,
  registration/lookup that rejects a changed definition under an existing
  `(name, version)` (immutability; a changed pipeline requires a new version),
  error taxonomy and classification (transient / rate-limited / permanent /
  unknown → codes), retry policy (defaults 3 / 1 s / ×2 / cap 30 s, full
  jitter, Retry-After capped), injectable clock and RNG, durability-mode
  validation (SYNC only), pinned-version guard raising
  `PIPELINE_VERSION_INCOMPATIBLE` without state change.
- **Out of scope:** DB access, API transport.
- **Exit evidence:** unit tests for hash stability, changed-definition
  rejection for an existing name/version, classification table, delay formula
  with seeded RNG (incl. Retry-After), ASYNC rejection, version guard leaves
  state untouched.

## T1-03 — Persistence repositories, control interface, run creation

- **Type:** feature · **Depends on:** T1-01, T1-02
- **Scope:** plain-SQL `psycopg` repositories (ADR-013); direct Python control
  interface (`engine.control`) operations listed in architecture §10;
  insert-only `register_pipeline` (no `UPDATE`/mutation path for
  `pipeline_definitions`: same name/version + same hash is idempotent, same
  name/version + different hash is rejected; immutability) and `create_run`
  (UUID, pinned version/hash, steps `PENDING`, `QUEUED`, event); duplicate-start
  idempotency: repeat `create_run` with the same `client_idempotency_key`
  returns existing run, never creates a second (globally unique
  initial-release limitation); queries for run/steps/attempts/events/checkpoints.
- **Out of scope:** gRPC/GraphQL; resume (T1-09/T1-10).
- **Exit evidence:** integration tests on test DB: run creation visible,
  unique IDs, pinned fields, step rows ordered; duplicate start returns same
  run (**TC-09**); re-registering a changed definition for the same
  `(name, version)` is rejected and the stored hash/JSON are unchanged; invalid
  definition rejected.

## T1-04 — Leases, heartbeat, normal claim, fencing helpers

- **Type:** feature · **Depends on:** T1-03
- **Scope:** normal claim (`QUEUED`; `RETRYING` due) with lease acquisition and
  `lease_generation+1`; heartbeat guarded update; fencing-guarded write helper
  applied to every worker write (predicate in ADR-004); lease release on retry
  scheduling; worker loop skeleton.
- **Out of scope:** recovery claim (T1-09), external step logic (T1-05).
- **Exit evidence:** integration tests: claim sets RUNNING + lease;
  concurrent normal claims yield one owner; heartbeat extends expiry; write with
  wrong owner/token/expired lease affects 0 rows and worker stops; no rows
  changed.

## T1-05 — Step execution, attempt lifecycle, SYNC checkpoint transaction

- **Type:** feature · **Depends on:** T1-04
- **Scope:** deterministic 4-step mock workload `collect_context → call_model →
  validate_result → store_result` (ADR-008); MockToolAdapter + ledger unique on
  idempotency key; open-attempt transaction (`STARTED`, key persisted before
  call); external call outside transaction; success transaction (attempt,
  step, run advance/COMPLETED, run_sequence, checkpoint, event) under fencing
  guard; crash points left to T1-08.
- **Out of scope:** retries/fallback (T1-06/T1-07), recovery (T1-09).
- **Exit evidence:** **TC-01** passes; checkpoint per completed step in order;
  all steps terminal-success ⇒ run `COMPLETED`; idempotency key persisted and
  visible on attempt; mock ledger shows one effect per key; crash before
  checkpoint commit is not visible as step success.

## T1-06 — Retry, backoff scheduling and restart-safe waiting

- **Type:** feature · **Depends on:** T1-05
- **Scope:** transient failure path: attempt FAILED, step/run RETRYING, persist
  `next_retry_at` (UTC), release lease, event; claim only when due; budget
  enforcement (`max_attempts=3`); permanent errors → no retry; malformed
  response validation path; Retry-After handling.
- **Out of scope:** fallback switching (T1-07).
- **Exit evidence:** **TC-02** (timeout first, retry succeeds with persisted
  delay), **TC-03** (permanent error no loop), **TC-10** (malformed → recorded
  validation error and policy outcome), **TC-13** (restart during wait → no
  early claim, due time respected); budget-exhaustion test.

## T1-07 — Fallback action switching and dual-error retention

- **Type:** feature · **Depends on:** T1-06
- **Scope:** fallback configuration on steps; action_kind FALLBACK and distinct
  idempotency key; triggers A (permanent/retryable-disallowed error) and B
  (primary budget exhausted); fallback budget 1; `FALLBACK_SUCCEEDED` with
  downstream continuation; both primary and fallback errors retained when both
  fail; run FAILED terminal; ADR-010 crash-during-fallback finalisation.
- **Out of scope:** multiple fallback actions.
- **Exit evidence:** **TC-04** (fallback succeeds, run continues), **TC-05**
  (both fail, run FAILED, both errors inspectable); key distinctness assertion.

## T1-08 — Persisted fault injection and environment gating

- **Type:** feature · **Depends on:** T1-05
- **Scope:** `fault_plans` registration via control interface (ADR-011); gate
  `FAULT_INJECTION_ENABLED=true` AND `APP_ENV != production` at registration
  and in worker adapter; atomic consumption; failure types: the seven v1.3
  §11.1 names (`API_TIMEOUT`, `BAD_TOOL_RESPONSE`, `CONNECTION_RESET`,
  `PROCESS_CRASH_AFTER_CHECKPOINT`, `PROCESS_CRASH_DURING_STEP`,
  `FALLBACK_FAILURE`, `SIDE_EFFECT_COMMIT_GAP`); crash via `os._exit` in
  worker subprocess only. HTTP 429 fault mapping remains unresolved (no fault
  type invented).
- **Out of scope:** dashboard/API fault endpoints (Tier 2).
- **Exit evidence:** unit/integration tests: each type deterministic for
  run/step/attempt; remaining_count/consumed_at audit; gate-off registration
  rejected (`FAULT_INJECTION_DISABLED`, no row) — engine side of **TC-08**;
  worker subprocess exits, control process survives.

## T1-09 — Shared recovery claim, reconciliation, crash handling

- **Type:** feature · **Depends on:** T1-04, T1-05, T1-07, T1-08
- **Scope:** `claim_run_for_recovery` exactly per ADR-003 (eligibility, single
  CTE/SKIP LOCKED statement, generation+1, resume_count+1, event); conflict
  semantics for active lease; worker recovery path: reconciliation of `STARTED`
  attempts against mock ledger, `INTERRUPTED_UNKNOWN` finalisation consumes
  budget (ADR-010), applied-effect → mark step succeeded from recorded output
  without duplicate call, not-applied → retry with same key, indeterminate →
  `AMBIGUOUS_EXTERNAL_OUTCOME` / FAILED; resume from first unfinished step only;
  version guard (ADR-005/006).
- **Out of scope:** scanner loop and manual-resume wrapper (T1-10).
- **Exit evidence:** **TC-06** (crash after step 2 → resumes at step 3, steps 1–2
  not re-executed, outputs retained), **TC-11** (crash after effect → ledger
  one effect, no duplicate, or documented hold), concurrent claim tests
  (one winner), active lease conflict, not-eligible/terminal conflict, crash
  during fallback ends FAILED no retry, version guard test.

## T1-10 — Recovery scanner, manual resume, retry-due dispatch

- **Type:** feature · **Depends on:** T1-09
- **Scope:** scanner loop (periodic, batch, oldest-expired first) calling the
  shared claim; retry-due wakeups via normal claim; `resume_run` control op
  (actor `operator`) calling shared claim, returning conflict cause; recovery
  processing pipeline consumes claimed leases (same code path as scanner);
  graceful stop of worker/scanner.
- **Out of scope:** REST endpoints, UI buttons (Tier 2).
- **Exit evidence:** **TC-07** (two concurrent resumes → one lease, no duplicate
  execution), **TC-12** (expired lease + stale worker write rejected under new
  generation), scanner-only recovery test, due-retry dispatch test, conflict
  cause assertions.

## T1-11 — Events, structured logging, redaction

- **Type:** feature · **Depends on:** T1-03, T1-05
- **Scope:** event emission for every transition with `run_id`, `step_key`,
  `status`, timestamp, actor, token where relevant; JSON logs with correlation
  ids; safe summaries (no secrets/raw sensitive payloads) in outputs/events;
  redaction test fixture.
- **Out of scope:** dashboards, telemetry backends.
- **Exit evidence:** test enumerating transitions and asserting event rows;
  sentinel-secret test shows the value absent from logs, events and stored
  summaries.

## T1-12 — Tier 1 test suite (TC matrix + TC-15)

- **Type:** test · **Depends on:** T1-05, T1-06, T1-07, T1-08, T1-09, T1-10, T1-11
- **Scope:** organised pytest suite against real PostgreSQL
  (`TEST_DATABASE_URL`), deterministic clock/RNG, per-test data isolation;
  automated tests for **TC-01…07, 09…13, 15** and engine-level gate check;
  explicit **TC-15** test: same step retried and replayed uses identical stored
  key; primary vs fallback keys differ; key unchanged across owner/generation
  changes; ledger one effect per key. §12.4 fault suite: kill -9 style
  termination, crash before/after checkpoint commit, timeout, malformed, 429
  with Retry-After, double resume with active lease and with expired lease.
- **Out of scope:** TC-08 API, TC-14, network/UI tests (Tier 2).
- **Exit evidence:** single documented command runs the suite green; output
  recorded (counts, duration); no skipped Tier 1 test unexplained.

## T1-13 — Chaos proof-of-recovery run set and report

- **Type:** test/evidence · **Depends on:** T1-12
- **Scope:** seeded deterministic chaos harness (seed recorded) exercising
  crash/expiry/retry/fallback/resume mixes over the mock workload with real
  worker subprocesses; target **500 runs** per §12.4, reported as target until
  measured; machine-readable + markdown report (runs executed, outcomes,
  recovery counts, duplicate-effect checks, stale-write rejections, unhandled
  errors, duration, seed); backoff timing still proven separately with injected
  clock (chaos may use a reduced test base delay, stated in report); demo
  recording from the same build/commit as the report is planned/recorded here.
- **Out of scope:** gRPC/GraphQL load tests, comparison benchmark (§20).
- **Exit evidence:** committed report generated by a re-runnable command from
  the recorded commit; ledger invariants hold (no duplicate applied effect);
  failures investigated and fixed or documented; report states achieved vs
  target count honestly.

## T1-14 — gRPC contract draft freeze

- **Type:** docs/contract · **Depends on:** T1-03 (operation set stable), T1-09, T1-10
- **Scope:** `contracts/proto/agent_execution.proto` covering v1.3 §9.1–9.2
  messages/methods (`RunWithRecovery`, `ResumeRun`, snapshots, error codes,
  severity/retryable fields); error-mapping table including ADR-005; status clearly
  marked **draft, not compiled/served in Tier 1**. Optional syntax review only
  if a protoc binary is available; compilation is not required to freeze the
  draft.
- **Out of scope:** gRPC server, generated stubs (Tier 2 first issue).
- **Exit evidence:** proto file reviewed against v1.3 §9 and committed; mapping
  table in docs; ADR-009 followed.

## T1-15 — Docs sync, known limitations, Tier 1 exit checklist evidence

- **Type:** docs/evidence · **Depends on:** T1-12, T1-13, T1-14
- **Scope:** update README (how to run, local Postgres Option A/B, no Docker),
  architecture status markers, requirement matrix statuses, known limitations
  (SYNC-only, mock workload, direct Python interface, proto draft only, deferred
  GitHub/CI, Tier 2 dashboard), Tier 1 exit checklist filled with exact
  commands/results; record any deviation as an ADR.
- **Out of scope:** Tier 2 design docs beyond what exists.
- **Exit evidence:** every Tier 1 exit criterion E1–E9 ticked with a link to
  executed evidence produced by this build; docs reviewed for consistency; then
  and only then Tier 2 may be opened.

---

## TC-15 (added) — Idempotency-key consistency

- **Requirement:** the key for a logical action is identical across retries,
  recovery replays and worker ownership changes, and distinct between primary
  and fallback (ADR-002).
- **Where:** asserted in T1-12 (test), built across T1-05/T1-06/T1-07/T1-09.
- **Exit evidence:** attempts for the same run/step/action show one key; ledger
  contains at most one applied effect per key; fallback key differs.

## Traceability summary

| Issue | Primary TCs | Tier 1 exit criteria touched |
|---|---|---|
| T1-00 | — | E9 |
| T1-01 | — | E1 |
| T1-02 | — | E7 |
| T1-03 | TC-09 | E2 |
| T1-04 | TC-12 (guard) | E5 |
| T1-05 | TC-01 | E2 |
| T1-06 | TC-02, TC-03, TC-10, TC-13 | E2, E3 |
| T1-07 | TC-04, TC-05 | E2, E6 |
| T1-08 | (TC-08 engine gate) | E3, E7 |
| T1-09 | TC-06, TC-11 | E2, E5, E6 |
| T1-10 | TC-07, TC-12 | E2, E3, E5 |
| T1-11 | — | E8 |
| T1-12 | TC-01…07, 09…13, 15, TC-08 gate | E2, E3, E4, E6, E7 |
| T1-13 | §12.4 chaos | E4, E6 |
| T1-14 | — | E8 |
| T1-15 | — | E8, E9 |

Ordering: T1-00 → T1-01 → T1-02 → T1-03 → T1-04 → T1-05 → (T1-06, T1-08
parallel) → T1-07 → T1-09 → T1-10 → T1-11 → T1-12 → T1-13 → T1-14 → T1-15.
