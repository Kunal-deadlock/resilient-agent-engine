# ADR-004: Run-state transitions and lease/fencing rules

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §6.1 (state machines), §6.4 (lease), §8.6 (fencing), TC-06, TC-07, TC-15

## Context

v1.3 names run states but does not enumerate every transition used by normal
dispatch, retry, fallback and recovery. Workers must be unable to commit after
losing their lease. A precise table removes ambiguity for implementation and
tests.

## Decision

### Run states

`QUEUED`, `RUNNING`, `RETRYING`, `RECOVERING`, `FAILED`, `COMPLETED`;
`PAUSED` and `CANCELLED` are **reserved** (valid enum values, no Tier 1
transition writes them).

### Allowed transitions

| From | To | Trigger |
|---|---|---|
| QUEUED | RUNNING | Dispatcher normal claim (lease acquired, generation+1) |
| QUEUED | FAILED | Validation / start failure before execution |
| RUNNING | RETRYING | Transient step failure with budget left: persist `next_retry_at` on the current step, release lease |
| RUNNING | COMPLETED | All steps terminal-success (`SUCCEEDED`/`FALLBACK_SUCCEEDED`/`SKIPPED`) |
| RUNNING | FAILED | Non-retryable failure, budget exhausted, fallback exhausted, or internal error |
| RUNNING | RECOVERING | Recovery claim while lease is expired (non-null) (ADR-003) |
| RETRYING | RUNNING | Normal dispatcher claim when retry is due (current step's `execution_steps.next_retry_at <= now()`) |
| RETRYING | FAILED | Terminal failure recorded |
| RECOVERING | RUNNING | Reconciliation succeeded; replay continues under same lease |
| RECOVERING | FAILED | Reconciliation indeterminate → `AMBIGUOUS_EXTERNAL_OUTCOME`, or pinned-version incompatible at resume |
| RUNNING | FAILED | Recovery claim then reconciliation failure (via RECOVERING only) |
| COMPLETED, FAILED | — | Terminal; never leave |
| PAUSED, CANCELLED | — | Reserved; no transitions in current scope |

No other transitions are permitted. All state writes occur inside a
transaction that also writes the event row.

A run in `RETRYING` during backoff remains on the normal dispatcher path and is
not recovery-eligible. Once a due retry is claimed by the dispatcher it
transitions to `RUNNING`; if that worker subsequently crashes and its lease
expires, recovery handles the expired `RUNNING` run.

### Normal claim (dispatcher)

Eligible when no lease is held:

- `QUEUED` with `lease_owner IS NULL`, or
- `RETRYING` whose current step (`execution_runs.current_step_key` to
  `execution_steps.step_key`) has `status = 'RETRYING'` and
  `next_retry_at <= now()`, and lease released/expired.

Normal claim sets `RUNNING`, new `lease_owner`, `lease_expires_at`,
`last_heartbeat_at`, and increments `lease_generation` (so every ownership
change has a fresh token). `resume_count` is **not** incremented.

### Lease and fencing guard

- Lease fields on `execution_runs`: `lease_owner TEXT`, `lease_expires_at
  TIMESTAMPTZ`, `last_heartbeat_at TIMESTAMPTZ`, `lease_generation BIGINT NOT
  NULL DEFAULT 0` (ADR-013).
- Lease TTL is configuration (default e.g. 30 s), heartbeat interval shorter
  (e.g. TTL/3).
- **Every worker write** to run, step, attempt or checkpoint state uses the
  guard in the same statement / transaction:

  ```sql
  ... WHERE run_id = :run_id
        AND lease_owner = :worker_id
        AND lease_generation = :token
        AND lease_expires_at > now()
  ```

  Zero affected rows = lease lost. The worker stops, rolls back, records
  nothing, and exits. There is no "force commit".
- Heartbeat is itself a guarded `UPDATE` of `lease_expires_at` and
  `last_heartbeat_at`; if it affects zero rows the worker stops.
- Attempt outcome rows are only finalised under the same guard inside the
  same transaction as the checkpoint/step change.

Trade-off: clock-based expiry means a worker whose lease expired but which was
not yet reclaimed still cannot commit. This is stricter than a pure fencing
token check and matches §8.6 ("expired worker must not commit"); recovery of
that run is the scanner's job.

### Step-level statuses

`PENDING`, `RUNNING`, `RETRYING`, `SUCCEEDED`, `FALLBACK_SUCCEEDED`, `FAILED`,
`SKIPPED`, `INTERRUPTED` (attempt outcome values tracked separately on
`execution_attempts.outcome`: `STARTED`, `SUCCEEDED`, `FAILED`,
`INTERRUPTED_UNKNOWN`).

## Consequences

- Every ownership change is observable via `lease_generation`.
- Stale workers are fenced by a single predicate; tests kill a worker between
  claim and write and assert zero effects.
- `next_retry_at` is stored on the current step (`execution_steps.next_retry_at`,
  located via `execution_runs.current_step_key`) so backoff survives restart.

## Alternatives considered

- Lease-expired-but-unreclaimed worker may still commit: rejected — violates
  §8.6 and makes expiry meaningless.
- Token check without expiry check: rejected for Tier 1; simpler but weaker.
- Per-write Python checks instead of SQL guard: rejected — TOCTOU race.
