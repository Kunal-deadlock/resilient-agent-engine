# ADR-002: Idempotency key format

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §7.4 (idempotency), §8.1, TC-15

## Context

Retries, replays after recovery, and fallback actions must not repeat an
external side effect. The key passed to a tool must be **stable** for the same
logical action regardless of how many times it is attempted, and **distinct**
between primary and fallback actions of the same step. v1.3 requires the key to
be derived from run + step (not from the attempt counter) and to remain
consistent across retries, replays and fallback.

## Decision

The idempotency key is:

```
key = "{run_id}:{step_key}:{action_kind}"
action_kind ∈ {"PRIMARY", "FALLBACK"}
```

- `run_id` is the run's server-generated UUID (canonical lowercase string).
- `step_key` is the step's stable identifier within the pipeline definition.
- `action_kind` is uppercase and distinguishes a primary action from a fallback
  action; a fallback never reuses the primary key.
- The key is computed once when the attempt is prepared and **persisted on
  `execution_attempts.idempotency_key`** before any external call. On replay or
  retry the stored value is reused; it is never recomputed from an attempt
  number, timestamp or random value.
- The attempt row also persists `action_kind` so diagnostics and ledger checks
  can verify consistency.
- The mock tool adapter in Tier 1 records applied effects in a ledger unique on
  `idempotency_key` and returns the prior result for duplicate keys.

## Consequences

- Every retry of the same step/action reuses the same key (asserted by TC-15).
- Primary and fallback of one step can both take effect, each at most once.
- Key length is bounded by the UUID + `step_key` limit (≤ 64 chars per §6.2) +
  action kind; stored as `TEXT` with a uniqueness check scoped per attempt
  identity? No — **not** unique in `execution_attempts` because retries share
  the key; uniqueness of applied effects lives in the external tool / ledger.
- `execution_attempts` may hold several rows with the same key; this is
  expected and is itself evidence of correct retry behaviour.

## Alternatives considered

- Including `attempt_number`: rejected — breaks stability across retries and
  replays.
- Including `lease_generation`/owner: rejected — a new recovery owner would
  generate a new key and duplicate a side effect that already succeeded.
- Random UUID per attempt: rejected — same reason.
