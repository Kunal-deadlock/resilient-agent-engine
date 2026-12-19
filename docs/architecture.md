# Architecture — AI Agent Execution Management & Recovery System

Authoritative source: `AI_Agent_Execution_Management_Project_Documentation_v1.3.docx`.
If this document and v1.3 disagree, v1.3 wins; decisions that interpret or
resolve v1.3 are recorded as ADRs in `docs/adr/` and linked below.

**Implementation status:** this document describes the target architecture.
As of 2026-12-20, T1-00 (project foundation/config) and T1-01 (PostgreSQL
schema + plain-SQL migration runner, ADR-013) are implemented. The execution
engine, repositories, worker, recovery and fault injection are not yet built;
constraints in §4 are in `migrations/0001_initial_schema.sql`.

---

## 1. Goals and non-goals

**Goals (Tier 1 engine proof):** durable synchronous step checkpoints; safe
retries with backoff; primary→fallback action switching; crash recovery by
lease expiry + fenced ownership; one atomic recovery claim; idempotent external
actions across retries/replays/fallback; deterministic fault injection; proof
of recovery over a seeded chaos run set.

**Non-goals in Tier 1:** gRPC/GraphQL network servers, REST/GraphQL schemas in
production form, dashboard UI, ASYNC durability (ADR-001), application
versioning compatibility policy/TC-14 behaviour (ADR-006), authentication
providers, auto-scaling, distributed workers on multiple hosts, real LLM/tool
integrations, parallel/branching pipelines, Docker Compose, CI wiring.

---

## 2. System context and topology

```
                         ┌──────────────────────────────────────────┐
                         │        PostgreSQL (SYNC state store)     │
                         │ runs · steps · attempts · checkpoints    │
                         │ events · fault_plans · mock ledger       │
                         └───────────────▲──────────────────────────┘
                                         │ single transactions,
                                         │ FOR UPDATE SKIP LOCKED,
                                         │ fencing guard on every write
        ┌────────────────────┐           │          ┌───────────────────────┐
        │ API / control side │───────────┴──────────│  Worker side          │
        │ (Tier 1: Python    │                      │  (Tier 1: worker      │
        │  interface;        │  claim/recovery      │   loop + subprocess   │
        │  Tier 2: gRPC/     │◄────────────────────►│   runner)             │
        │  GraphQL/dashboard)│                      │  heartbeat · execute  │
        └─────────┬──────────┘                      └──────────┬────────────┘
                  │                                            │
       register definitions, runs,                     fake tool adapter
       fault plans, resume, queries                    (ledger keyed by
                                                       idempotency key)
```

**Processes:**

- **API/control process** (Tier 1: imported Python package; Tier 2: gRPC server
  behind GraphQL gateway). Owns validation, run/definition/fault-plan creation,
  `resumeExecution`, queries and the background **scanner**. Never performs
  step execution.
- **Worker process** (Tier 1: worker loop + subprocess for crash faults). Claims
  normal work and recovery work, heartbeats its lease, runs steps, writes
  checkpoints. Crash faults `os._exit` only this process.
- **PostgreSQL** is the only durable store and coordination mechanism. No
  Redis/queue in Tier 1.

**Tier 2 additions:** gRPC execution service (`proto/agent_execution.proto`),
GraphQL gateway, Next.js dashboard (polling every 2–5 s), CI workflow,
docker-compose. Tier 3: ASYNC durability, `@durable_step` SDK, deeper
integrations (see `docs/implementation/tier-boundaries.md`).

---

## 3. Component boundaries (v1.3 §15 mapping)

Planned repository layout for Tier 1 (names indicative; fixed in T1-00):

| Component | Tier 1 responsibility | Must not do |
|---|---|---|
| `engine.domain` | Pipeline definition model, step/run/attempt statuses, error codes, retry/fallback policy objects | I/O |
| `engine.persistence` | Plain-SQL `psycopg` repositories implementing guarded writes and atomic claims; migrations via `engine.migrations` (ADR-013) | Business policy |
| `engine.orchestrator` | Run creation, prepare attempt, execute step, finalize outcome, checkpoint write in transactions; normal claim | Speak HTTP/gRPC |
| `engine.recovery` | `claim_run_for_recovery`, reconciliation against tool ledger, resume/replay ordering, pinned-version guard | Own a second claim SQL path |
| `engine.retry` | Error classification, backoff with full jitter + Retry-After, attempt/fallback budget decisions | External calls |
| `engine.adapters` | Tool adapter interface, deterministic mock adapter + mock ledger, fault-plan consumption | Decide retry policy |
| `engine.faults` | Fault-plan registration/validation, gating by env flag | Crash the API process |
| `engine.scanner` | Periodic recovery loop calling the shared claim, plus retry-due dispatch loop | Duplicate claim logic |
| `engine.worker` | Leases, heartbeat, polling, execution loop, child process entrypoint | Expose API |
| `engine.control` | Direct Python facade used by tests/CLI (Tier 2 wraps it with gRPC) | Bypass guards |
| `contracts/proto/agent_execution.proto` | Contract draft frozen at Tier 1 exit (ADR-009) | Served in Tier 1 |

Tier 2 adds `grpc_server/`, `graphql_gateway/`, `dashboard/`, `workers/` split
if needed. The Tier 1 `engine.control` surface is the single seam.

---

## 4. Data model (Tier 1)

Exact DDL is in `migrations/0001_initial_schema.sql` (ADR-013; v1.3 §7.2 names
are authoritative):

| Table | Key columns / constraints |
|---|---|
| `pipeline_definitions` | `id UUID`, `name`, `version`, `definition_hash` (SHA-256 hex of canonical JSON), `definition_json JSONB`, `created_at`; unique `(name, version)`; insert-only/immutable |
| `execution_runs` | `id UUID`, `pipeline_id FK`, `pipeline_version`, `pipeline_definition_hash`, `client_idempotency_key NULL UNIQUE`, `status`, `durability_mode` CHECK = `SYNC`, `current_step_key NULL`, `version BIGINT NOT NULL DEFAULT 0`, `next_checkpoint_sequence BIGINT NOT NULL DEFAULT 1`, `resume_count INT NOT NULL DEFAULT 0`, `input_json NULL`, `metadata JSONB NOT NULL DEFAULT '{}'`, `failure_code NULL`, `lease_owner NULL`, `lease_expires_at NULL`, `last_heartbeat_at NULL`, `lease_generation BIGINT NOT NULL DEFAULT 0`, `needs_operator_attention BOOLEAN NOT NULL DEFAULT false`, `attention_reason NULL`, `created_at`, `updated_at`, `completed_at NULL`; `(lease_owner IS NULL) = (lease_expires_at IS NULL)` |
| `execution_steps` | `id UUID`, `run_id FK`, `step_key`, `step_order INT >= 0`, `status`, `current_action_kind` (`PRIMARY`/`FALLBACK`), `attempt_count` (primary attempts used), `max_attempts` default 3, `fallback_count DEFAULT 0` CHECK `0..1`, `input_json NULL`, `output_json NULL`, `error_code NULL`, `error_summary NULL`, `next_retry_at NULL`, `created_at`, `updated_at`, `started_at NULL`, `finished_at NULL`; unique `(run_id, step_key)` and `(run_id, step_order)`; `attempt_count <= max_attempts`. No `primary_idempotency_key` column (ADR-013) |
| `execution_attempts` | `id UUID`, `step_id FK`, `action_kind`, `attempt_number >= 1`, `started_at`, `finished_at NULL`, `outcome` (`STARTED`, `SUCCEEDED`, `FAILED`, `INTERRUPTED_UNKNOWN`), `error_code NULL`, `safe_error_summary NULL`, `idempotency_key`, `duration_ms NULL >= 0`; unique `(step_id, action_kind, attempt_number)`; `STARTED` iff `finished_at IS NULL` |
| `execution_checkpoints` | `id UUID`, `run_id FK`, `step_key` NOT NULL, `step_order` NOT NULL, `run_sequence BIGINT >= 1` (assigned while holding the run row lock), `checkpoint_type TEXT NOT NULL`, `status TEXT NOT NULL` (non-empty TEXT, no invented CHECK domain), `input_snapshot JSONB NULL`, `output_snapshot JSONB NULL`, `attempt_number >= 1`, `next_step_key NULL`, `idempotency_key`, `pipeline_version`, `pipeline_definition_hash`, `schema_version INT DEFAULT 1`, `created_at`; unique `(run_id, run_sequence)`; `execution_checkpoints_step_success_fields_check` requires non-empty `step_key` and `step_order >= 0` when `checkpoint_type = 'STEP_SUCCESS'`; append-only |
| `execution_events` | `id UUID`, `run_id FK`, `step_key NULL`, `event_type`, `actor` CHECK (`worker`/`scanner`/`operator`/`system`), `lease_generation NULL`, `message NULL`, `details JSONB NOT NULL DEFAULT '{}'`, `created_at`; append-only; index `(run_id, created_at, id)` |
| `fault_plans` | per ADR-011: `id UUID`, `run_id FK`, `step_key`, `failure_type` CHECK in the seven v1.3 §11.1 names, `fail_on_attempt NULL >= 1`, `remaining_count >= 0`, `created_at`, `consumed_at NULL` |
| `mock_tool_effects` (ledger) | `id UUID`, `idempotency_key UNIQUE`, `step_key`, `action_kind` CHECK (`PRIMARY`/`FALLBACK`), `result_json JSONB`, `applied_at`; insert-once proof of external effect |

Notes / invariants:

- **Pipeline immutability:** `pipeline_definitions` rows are insert-only;
  changed definitions require a new `(name, version)` row. Runs and
  checkpoints pin `pipeline_version` + `pipeline_definition_hash` at creation
  (ADR-006), and resume compares them before continuing. Enforcement in code is
  scheduled: T1-02 (canonical hash + change rejection for an existing
  name/version) and T1-03 (insert-only `register_pipeline`, pinned
  `create_run`), with the resume comparison in T1-09. The schema adds
  history-preserving `ON DELETE RESTRICT` FKs, not a trigger.
- **Idempotency key:** exactly `"{run_id}:{step_key}:{action_kind}"` persisted
  on `execution_attempts` (and checkpoint). Primary retries/replays reuse the
  `PRIMARY` key; fallback uses a distinct `FALLBACK` key; attempt number is
  never included (ADR-002/ADR-013).
- **Client key limitation:** `client_idempotency_key` is globally unique when
  present (multiple NULLs allowed); there is no tenant/client scope in the
  initial release.
- `durability_mode` is retained for §7.6 and rejects anything but `SYNC`
  (ADR-001). `max_attempts` is per step; fallback budget is one attempt
  (ADR-010).
- Output/input JSON is limited to safe summaries for display; secrets are
  never stored (see §12).

---

## 5. Lifecycle and state machines

Run states: `QUEUED`, `RUNNING`, `RETRYING`, `RECOVERING`, `FAILED`,
`COMPLETED`; `PAUSED`, `CANCELLED` reserved. Step states: `PENDING`, `RUNNING`,
`RETRYING`, `SUCCEEDED`, `FALLBACK_SUCCEEDED`, `FAILED`, `SKIPPED`,
`INTERRUPTED`. Attempt outcomes: `STARTED`, `SUCCEEDED`, `FAILED`,
`INTERRUPTED_UNKNOWN`.

Full transition table, lease fields, and the **fencing guard** are normative in
**ADR-004**. Summary:

- Every ownership change increments `lease_generation`; workers receive the
  token at claim time.
- **Every worker write** carries `lease_owner = :worker AND lease_generation =
  :token AND lease_expires_at > now()`. Zero rows = lease lost → stop, roll
  back, write nothing.
- Heartbeat is a guarded update of the expiry; losing it stops the worker.
- Terminal runs (`COMPLETED`, `FAILED`) never change state again.

### Step execution flow (worker, under lease)

1. Load next runnable step from DB; compute `action_kind` and attempt ordinal.
2. Consume matching fault plan atomically (ADR-011), if any.
3. **Before external call:** in one transaction, open attempt row
   (`STARTED`, `action_kind`, `attempt_number`, `idempotency_key` per ADR-002),
   set step `RUNNING`, run `RUNNING`, write `STEP_ATTEMPT_STARTED` event —
   all guarded by fencing predicate.
4. Execute adapter call **outside** the DB transaction with the idempotency
   key (never derived from attempt number; persisted in step 3).
5. Classify outcome (see §7). On transient failure inside `max_attempts`, in
   one guarded transaction: attempt `FAILED`, step `RETRYING`, run `RETRYING`,
   persist `next_retry_at = now() + delay`, **release lease** (`lease_owner =
   NULL, lease_expires_at = NULL`), event. On terminal/fallback paths follow
   §7.
6. **On success:** in one guarded transaction: attempt `SUCCEEDED`; step
   `SUCCEEDED` (or `FALLBACK_SUCCEEDED`), write output; if all steps terminal
   → run `COMPLETED` + `completed_at` + event, else keep/advance `RUNNING`;
   allocate `run_sequence` while holding the run row lock; insert checkpoint;
   append event. Commit. This is the SYNC durability point: step success is
   never visible without its checkpoint.

### Step status decisions

- Primary success → `SUCCEEDED`.
- Primary failures and attempts exhausted → if a fallback action is configured
  and fallback budget remains, the step stays `RETRYING` with `action_kind =
  FALLBACK`, and the run becomes `RETRYING` with `next_retry_at = now()`
  (immediate). If the fallback succeeds → step `FALLBACK_SUCCEEDED`; if the
  fallback fails → step `FAILED`.
- No compatible action left → step `FAILED`; run `FAILED` (or step failure is
  terminal for the run).
- Steps after the current one stay `PENDING`; completed steps stay completed.

### Crash cases (worker dies)

- **Before attempt row commit:** no attempt exists; claim recovery → step still
  `PENDING`/`RUNNING` without attempt; reconcile finds no `STARTED` attempt →
  execute.
- **After attempt row `STARTED`, before external effect:** recovery finds
  `STARTED` attempt; ledger lookup for its idempotency key shows no effect →
  finalise attempt `INTERRUPTED_UNKNOWN` (consumes budget, ADR-010), retry if
  budget remains using the **same key**.
- **After external effect, before checkpoint commit:** ledger shows effect
  applied → finalise attempt as `INTERRUPTED_UNKNOWN` then mark step
  `SUCCEEDED` with the recorded output (or `FALLBACK_SUCCEEDED` if it was a
  fallback attempt), write checkpoint, continue. No duplicate call is needed.
- **After checkpoint commit:** step already terminal; recovery skips it.
- **During fallback attempt:** fallback attempt `INTERRUPTED_UNKNOWN`, step and
  run `FAILED`, both primary and fallback errors retained, no fallback retry
  (ADR-010).

---

## 6. Recovery and claim protocol

- **One function** `claim_run_for_recovery(run_id, actor, owner_id, lease_ttl)`
  implements eligibility, single-statement claim, lease issue, generation
  increment, `resume_count` increment and event append. Scanner and manual
  resume both call it (ADR-003).

Eligibility:

```
(
    (status = 'RUNNING'
        AND lease_expires_at IS NOT NULL
        AND lease_expires_at < now())
    OR
    (status = 'RECOVERING'
        AND (lease_owner IS NULL OR lease_expires_at < now()))
)
AND EXISTS (step with status NOT IN ('SUCCEEDED','FALLBACK_SUCCEEDED','SKIPPED'))
```

SQL shape:

```sql
WITH candidate AS (
  SELECT id FROM execution_runs
  WHERE id = :run_id                 -- scanner: no id filter, ORDER BY lease_expires_at, LIMIT :n
    AND <eligibility predicate>
  FOR UPDATE SKIP LOCKED
)
UPDATE execution_runs r
SET status = 'RECOVERING',
    lease_owner = :owner,
    lease_expires_at = now() + :ttl,
    last_heartbeat_at = now(),
    lease_generation = r.lease_generation + 1,
    resume_count = r.resume_count + 1,
    updated_at = now()
FROM candidate c WHERE r.id = c.id
RETURNING r.*, r.lease_generation AS token;
```

- Active lease ⇒ claim returns **conflict**; zero rows for manual resume is
  reported with cause (active lease vs not eligible vs terminal).
- Claim is followed in the same worker loop by reconciliation: load pinned
  definition, verify compatibility (raise `PipelineVersionIncompatible`, ADR-005,
  leaving run unchanged), inspect steps/attempts, query ledger, finalise
  interrupted attempts, advance or fail, then set `RUNNING` and continue
  executing under the new token. `RECOVERING → FAILED(AMBIGUOUS_EXTERNAL_OUTCOME)`
  when reconciliation cannot decide.
- **Scanner** (Tier 1 worker host or separate process) periodically calls the
  shared claim for eligible runs with expired leases and also wakes runs in
  `RETRYING` whose current step is due (normal claim). Interval and batch size
  configurable; idempotent and safe to run concurrently with operators.
- **RETRYING lookup (dispatcher):** the due time is persisted on the step, not
  on the run. A `RETRYING` run's current step is named by
  `execution_runs.current_step_key`; the dispatcher joins
  `execution_steps s ON s.run_id = r.id AND s.step_key = r.current_step_key`
  and requires `r.status = 'RETRYING'`, `s.status = 'RETRYING'`,
  `r.lease_owner IS NULL` (retry scheduling releases the lease) and
  `s.next_retry_at <= now()` before issuing the normal claim. A future
  `next_retry_at` is never woken early; after acquiring the lease the worker
  re-reads that step and checks the due time again inside the claim
  transaction. `idx_execution_steps_due_retry` is the partial index
  `(next_retry_at) WHERE status = 'RETRYING' AND next_retry_at IS NOT NULL`.
- **Manual resume** (`resumeExecution` in v1.3 §9.3): calls the same claim with
  actor `operator`; returns conflict if a live lease exists or no unfinished
  step exists.

---

## 7. Retry, fallback and error classification

Defaults (v1.3 §8.3): `max_attempts = 3` total primary attempts, base delay
1 s, multiplier 2, cap 30 s, **full jitter**, `Retry-After` respected but
bounded by the cap; fallback max attempts = 1 (ADR-010).

- **Classification** (Tier 1 error codes):
  - *transient*: `TIMEOUT`, `TOOL_UNAVAILABLE`, `CONNECTION_RESET`,
    `RATE_LIMITED`, `HTTP_429`, `HTTP_5XX_RETRYABLE` — retryable.
  - *rate limited*: `RATE_LIMITED` carries optional `retry_after_seconds`;
    delay = `min(cap, max(backoff_delay, retry_after))` (jitter applied within
    cap for non-RateLimit errors; for Retry-After, honour it, capped).
  - *permanent*: `INVALID_INPUT`, `SCHEMA_VALIDATION`, `MALFORMED_RESPONSE`,
    `AUTH_FAILED`, `FORBIDDEN`, `UNSUPPORTED_DURABILITY_MODE`,
    `PIPELINE_VERSION_INCOMPATIBLE` — no retry; go to fallback where allowed.
  - *unknown*: any unexpected exception is classified as `UNKNOWN_ERROR` and
    handled as non-retryable, with a short error summary recorded on the
    attempt. Changing this classification requires an ADR.
- **Backoff:** for failure of attempt `k` (1-based): `cap_k = min(cap,
  base * multiplier^(k-1))`; delay = `random_uniform(0, cap_k)` (full jitter)
  via injectable RNG/clock for deterministic tests. `Retry-After` overrides
  with `min(cap, retry_after)`.
- **Fallback trigger A:** primary action fails with a permanent/unretryable
  error and a fallback action is configured → switch immediately.
- **Fallback trigger B:** primary retry budget is exhausted and a fallback
  action is configured → switch to fallback.
- A step with no fallback action that exhausts retries fails the run.
- Retry-due runs are claimed via the normal claim path (lease released on
  scheduling, so no lease is held during backoff). The due timestamp is the
  current step's `execution_steps.next_retry_at`; see §6 for the dispatcher
  join on `execution_runs.current_step_key`.

---

## 8. Idempotency

- Key = `"{run_id}:{step_key}:{action_kind}"` (ADR-002), persisted on the
  attempt at creation (`execution_attempts.idempotency_key`, copied to the
  checkpoint); never derived from attempt number or owner/token. There is no
  separate per-step key column (ADR-013).
- Retries, reconciliation replays and recovery after ownership changes reuse
  the stored key; fallback uses `action_kind = FALLBACK`, a distinct key.
- Mock tool adapter: `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING` in
  the ledger plus deterministic result; returns the previously recorded result
  for duplicates and increments an "applied" counter only on first insert.
  This models an exactly-once external effect and makes TC-11/TC-15 provable.
- Passed to every tool call, including after reconciliation decides the effect
  is missing.

---

## 9. Fault injection

- Persisted `fault_plans` rows, consumed atomically before a step executes
  (ADR-011 and its SQL sketch).
- Supported fault types are exactly the seven v1.3 §11.1 names:
  `API_TIMEOUT`, `BAD_TOOL_RESPONSE`, `CONNECTION_RESET`,
  `PROCESS_CRASH_AFTER_CHECKPOINT`, `PROCESS_CRASH_DURING_STEP`,
  `FALLBACK_FAILURE`, `SIDE_EFFECT_COMMIT_GAP`. HTTP 429 fault injection (and
  its mapping to a fault-plan type) is explicitly **unresolved**: v1.3 §11.1
  defines no 429 fault type, so none is invented here; Retry-After behaviour
  is still part of retry policy and the §12.4 test suite.
- Crash execution: worker subprocess calls `os._exit(1)`; API/control process
  unaffected.
- Gate: `FAULT_INJECTION_ENABLED=true` AND `APP_ENV != production`; otherwise
  registration rejected with `FAULT_INJECTION_DISABLED` and no plan is stored.
- A second-layer gate in the worker adapter refuses to honour faults when the
  gate is off (defence in depth).

---

## 10. Contracts and API surfaces (tier placement)

- **Tier 1:** direct Python interface `engine.control` (operations:
  `register_pipeline`, `create_run`, `get_run`, `list_runs`, `resume_run`,
  `register_fault_plan`, `scan_once`, `process_next` / worker loop). The
  proto file `contracts/proto/agent_execution.proto` is written as a draft
  contract matching v1.3 §9.1–9.2 and frozen at Tier 1 exit; **not** compiled.
- **Tier 2:** gRPC service implementing the proto, GraphQL gateway (schema per
  v1.3 §9.2, errors as `success/failure` payloads), dashboard, API/UI error
  mapping for `PIPELINE_VERSION_INCOMPATIBLE` (ADR-005), and TC-14/§7.7.
- Error codes used in Tier 1 (stable strings): `INVALID_INPUT`,
  `SCHEMA_VALIDATION`, `MALFORMED_RESPONSE`, `TIMEOUT`, `RATE_LIMITED`,
  `TOOL_TRANSIENT_ERROR`, `TOOL_PERMANENT_ERROR`, `AUTH_FAILED`, `FORBIDDEN`,
  `DURABILITY_MODE_UNSUPPORTED`, `PIPELINE_VERSION_INCOMPATIBLE`,
  `AMBIGUOUS_EXTERNAL_OUTCOME`, `RETRY_BUDGET_EXHAUSTED`,
  `FALLBACK_FAILED`, `FAULT_INJECTION_DISABLED`, `UNKNOWN_ERROR`,
  `RUN_TERMINAL`, `LEASE_CONFLICT`, `RUN_NOT_RECOVERABLE`.

---

## 11. Security, logging, observability (Tier 1)

- No secrets in code; `.env` gitignored, `.env.example` documents variables.
- Logs/events carry `run_id`, `step_key`, `attempt`, `action_kind`,
  `lease_generation`, `idempotency_key`, error code — never full prompts,
  tokens or raw credentials. Test fixtures use synthetic data.
- `execution_events` is the observability source for Tier 2 timeline; Tier 1
  tests inspect it for audit claims.
- Structured JSON logging to stdout with correlation IDs; no external
  telemetry backend in Tier 1.
- Since dashboard/API auth is Tier 2, Tier 1 control interface is local-only.

---

## 12. Transaction boundaries (summary)

| Action | Single transaction? | Guarded by fencing? |
|---|---|---|
| Create run + steps + event | Yes | No (no lease yet); run starts `QUEUED` |
| Normal claim | Yes (state + lease + event) | n/a (eligibility checked in same statement) |
| Recovery claim | Yes (ADR-003 SQL + event) | n/a |
| Open attempt (STARTED) | Yes | Yes |
| Heartbeat | Yes | Yes (`lease_owner`, `lease_generation`, update expiry) |
| Timeout/transient failure → schedule retry | Yes (attempt, step, run, release lease, event) | Yes |
| Success → advance/complete + checkpoint | Yes (attempt, step, run, run_sequence, checkpoint, event) | Yes |
| Reconciliation finalisation of interrupted attempt | Yes | Yes |
| Fallback switch | Yes | Yes |

No external tool call is made inside a DB transaction.

---

## 13. Tier gates

- **Tier 1** = engine proof (this document minus Tier 2 surfaces) and must pass
  every Tier 1 exit criterion in `docs/implementation/tier-boundaries.md` with
  executed test evidence before any Tier 2 work starts.
- **Tier 2** = gRPC/GraphQL/dashboard minimum (mandatory), versioning/TC-14,
  compose/CI, advanced dashboard stretch only after mandatory items.
- **Tier 3** = ASYNC durability, SDK, broader integrations.
- §18 is the overall final-acceptance checklist and its 24 items are tracked
  separately from the Tier 1 exit checklist; they are not all Tier 1 items.

---

## 14. Local database and environment (ADR-012)

- Docker is unavailable on the development machine. No Docker prerequisite for
  Tier 1.
- Option A (default): native PostgreSQL 18.7 at `127.0.0.1:5432` (trust auth,
  data dir `D:/new/data`); create dedicated `agent_execution_dev` and
  `agent_execution_test` only; never connect to `credvault` or
  `credvault_test`.
- Option B (hermetic `scripts/pg-ephemeral.ps1` using PG 17 binaries on port
  `55432`) was deferred and is not part of T1-00/T1-01.
- `TEST_DATABASE_URL` selects the test DB. Test helpers never fall back to
  `DATABASE_URL`, require a loopback host and exact database name
  `agent_execution_test`, re-check `current_database()` before resetting the
  `public` schema, and apply migrations via `engine.migrations` (ADR-013).
- CI: GitHub Actions `services: postgres` when hosting is enabled; CI results
  are not claimed before a remote exists. `docker-compose.yml` is Tier 2.

---

## 15. Decision index

| Decision | ADR |
|---|---|
| SYNC-only durability | ADR-001 |
| Idempotency key format | ADR-002 |
| Shared atomic recovery claim / eligibility resolution | ADR-003 |
| Run states, lease fencing guard | ADR-004 |
| Unsafe-resume error mapping | ADR-005 |
| Version pinning tier boundary / TC-14 in Tier 2 | ADR-006 |
| Required dashboard vs stretch | ADR-007 |
| Initial mock workload | ADR-008 |
| Direct Python interface in Tier 1; proto draft; gRPC Tier 2 | ADR-009 |
| Interrupted attempt consumes budget; fallback crash rules | ADR-010 |
| Persisted fault plans | ADR-011 |
| Local Postgres without Docker | ADR-012 |
| Plain SQL + psycopg + minimal migration runner | ADR-013 |

Open questions pending mentor feedback (v1.3 §17.1) are recorded in the
requirement matrix as not blocking Tier 1 unless they change a recorded
decision; any change requires a superseding ADR.
