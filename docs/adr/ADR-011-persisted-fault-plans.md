# ADR-011: Fault injection via persisted `fault_plans` rows

- **Status:** Accepted (fault-type list corrected 2026-12-20 per ADR-013)
- **Date:** 2026-12-18
- **References:** v1.3 §11.1 (supported test faults), §12.4 (fault suite), §16.1
  (fault injection), TC-08

## Context

Chaos and proof-of-recovery tests must inject deterministic faults (timeouts,
malformed responses, connection resets, process crashes, fallback failure,
side-effect/commit gaps) at a specific step/attempt. Tests may run the worker
in a separate process, so an in-memory hook cannot be used for crash faults.

## Decision

- Fault configurations are persisted in a **`fault_plans`** table:

  `id, run_id, step_key, failure_type, fail_on_attempt NULL, remaining_count, created_at, consumed_at`.

  `failure_type` is constrained to the **seven fault types listed in v1.3
  §11.1**:

  | `failure_type` | Injection point / expected behaviour |
  |---|---|
  | `API_TIMEOUT` | Selected step call, before response; transient retry within policy |
  | `BAD_TOOL_RESPONSE` | Tool returns malformed or schema-invalid payload |
  | `CONNECTION_RESET` | During external service call; safe retry via idempotency key |
  | `PROCESS_CRASH_AFTER_CHECKPOINT` | After committed success checkpoint; restart skips the step |
  | `PROCESS_CRASH_DURING_STEP` | After step starts, before success checkpoint |
  | `FALLBACK_FAILURE` | Fallback operation fails; persist both errors, fail step/run |
  | `SIDE_EFFECT_COMMIT_GAP` | External effect succeeds, worker dies before local success commit |

  `fail_on_attempt` (nullable) matches the step's attempt ordinal; null matches
  the next attempt. `remaining_count` defaults to 1 and must be `>= 0`.

- **HTTP 429 mapping is explicitly unresolved.** v1.3 §11.1 contains no 429
  fault type. No fault type is added or silently substituted here; the
  classification/Retry-After test path will be decided in the retry/fault
  implementation tasks and recorded as an ADR if it needs a new fault type.

- Before executing a step, the worker atomically consumes a matching plan:

  ```sql
  UPDATE fault_plans SET consumed_at = now(), remaining_count = remaining_count - 1
  WHERE run_id = :run_id AND step_key = :step_key AND consumed_at IS NULL
    AND remaining_count > 0
    AND (fail_on_attempt IS NULL OR fail_on_attempt = :attempt_number)
  RETURNING *;
  ```

- Crash types are executed **only in the worker process** via `os._exit(1)` at
  the designated point (before effect, after effect before checkpoint commit,
  after committed checkpoint). The API/server process never crashes.
- The whole mechanism is gated by `FAULT_INJECTION_ENABLED=true` and
  `APP_ENV NOT IN ('production')`. Registering a fault plan in production
  returns an error (TC-08).
- Tier 1 exposes fault-plan registration through the direct Python interface;
  Tier 2 exposes it through API/dashboard.

## Consequences

- Faults survive across worker restarts and are deterministic for a given
  run/step/attempt.
- Tests can combine a fault plan with chaos kill/restart and inspect attempt
  counters and the mock ledger.
- Consumed plans remain for audit.

## Alternatives considered

- Environment-variable hooks / monkeypatching: rejected — cannot affect a
  crashed subprocess deterministically and leaves no audit trail.
- Fault plans in Redis/queue: rejected — unnecessary infrastructure.
