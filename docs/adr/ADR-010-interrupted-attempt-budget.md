# ADR-010: Interrupted attempt consumes an attempt from the budget

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §8.3 (retries/fallback), §8.6, §6.1, TC-11, TC-06

## Context

When a worker dies mid-attempt, the run resumes later. Two questions must be
answered consistently: does that interrupted attempt count against
`max_attempts`, and what happens when the crash occurs during a fallback
attempt?

## Decision

1. **Interrupted primary attempt counts.** `max_attempts` (default 3) is a
   total budget of primary attempts, not just completed failures. An attempt
   found `STARTED` with an unknown outcome after a crash is finalised as
   `INTERRUPTED_UNKNOWN` and consumes one primary attempt. Recovery then
   decides via the tool/idempotency ledger whether the external effect already
   happened:
   - effect applied → treat as succeeded, continue with next step;
   - not applied → retry the step if budget remains (with the same idempotency
     key), else fail with the appropriate error;
   - outcome unknown/indeterminate (reconciliation cannot decide) → mark the
     run/step `FAILED` with `AMBIGUOUS_EXTERNAL_OUTCOME`; manual review.
2. **Fallback budget is separate** (default 1 fallback action per step) and is
   only consumed by an actual fallback attempt. A primary crash never silently
   starts a fallback; it consumes the primary budget first.
3. **Crash during a fallback attempt:** the fallback attempt is finalised as
   `INTERRUPTED_UNKNOWN`; the step becomes `FAILED`; the original primary error
   and the fallback interruption are both retained in attempt history; **no
   fallback retry** is attempted automatically. The run status follows the
   normal terminal rules (FAILED, or step failure handling where no retries
   remain).

## Consequences

- A single crash with default `max_attempts=3` leaves two primary attempts for
  recovery/retry.
- Tests assert exact counts: crash + resume with applied effect does not burn a
  second execution; crash before effect burns one attempt and retries.
- Crash-during-fallback ends in a deterministic failed state instead of
  looping.

## Alternatives considered

- Interrupted attempt does not consume budget: rejected — a repeatedly crashing
  step would retry forever.
- Auto-retry fallback after crash: rejected — fallback is already the last
  resort; ambiguous external effects must be surfaced, not multiplied.
