# ADR-001: SYNC-only durability in the current scope

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §7.6 (durability modes), §19 (tiers), §18

## Context

v1.3 defines two durability modes: **SYNC** (the worker durably commits step
state before/after each external action) and **ASYNC** (checkpoints written by
an asynchronous persistence path). ASYNC couples recovery correctness to
persister lag and substantially grows the crash-consistency proof surface.
The project brief allows scoping when stated honestly, provided the limitation
is documented and never silently ignored.

## Decision

1. The engine accepts a `durability_mode` attribute on run creation, but in the
   current scope the **only accepted value is `SYNC`**.
2. Any other value is rejected at validation with a permanent,
   non-retryable error (`DURABILITY_MODE_UNSUPPORTED`).
3. The schema still carries `durability_mode` on `execution_runs` (default and
   check constraint `SYNC`) so ASYNC can be added later without a breaking
   migration of existing runs.
4. ASYNC remains a **known limitation**, listed in the final README/report.
   It is not implemented, tested, or claimed.

## Consequences

- Recovery proof (TC-06, TC-07, TC-11, §12.4 chaos) relies on exactly one
  durability path: the synchronous checkpoint transaction.
- Tests assert that requesting `ASYNC` fails predictably.
- A future ASYNC mode requires a new ADR covering ordering, visibility and
  checkpoint-lag bounds; it must not reuse the SYNC guarantees unchecked.

## Alternatives considered

- Implement both modes now: rejected — doubles the crash-consistency proof and
  the Tier 1 surface without any workload requirement for it.
- Ignore the field: rejected — silently accepting an unsupported mode would
  violate §7.6 expectations.
