# ADR-005: Unsafe-resume compatibility error mapping

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §7.7 (unsafe resume), §9.2/§9.6 (error model), TC-14

## Context

v1.3 §7.7 requires resuming or retrying a run pinned to an incompatible
pipeline definition/version to fail safely, leaving the run untouched and
flagging it for the operator. The API error mapping (§9.6) predates the §7.7
check and does not name a code for it. API surfaces are Tier 2 (ADR-009), but
the mapping must be fixed before the error model is implemented.

## Decision

Introduce error code **`PIPELINE_VERSION_INCOMPATIBLE`** at the engine layer.

| Surface | Mapping |
|---|---|
| Engine (Python) | raises `PipelineVersionIncompatible`; operation makes **no** state change to the run/step attempts |
| gRPC (Tier 2) | `FAILED_PRECONDITION`, error details `code = PIPELINE_VERSION_INCOMPATIBLE`, message naming run, pinned version/hash and current version/hash |
| GraphQL (Tier 2) | payload `success: false`, `failure.code = PIPELINE_VERSION_INCOMPATIBLE`, human-readable message; no partial payload |
| Dashboard (Tier 2) | run/step shows `PIPELINE_VERSION_INCOMPATIBLE` label with pinned vs current version; retry/resume controls disabled |

Additional rules:

- The run is **flagged** (e.g. `needs_operator_attention` reason/server-side
  marker and event `PIPELINE_VERSION_INCOMPATIBLE`) but its execution status is
  **not** rewritten to `FAILED`; it remains resumable only with a compatible
  definition or explicit operator action outside scope.
- The check compares the run's pinned pipeline identity (version + definition
  hash + schema/step set — see ADR-006) to the registry entry before any
  resume/retry claim.
- No external action is attempted when the check fails.

## Consequences

- Tier 1 asserts the engine-layer error and unchanged state with a direct
  test; HTTP/gRPC/GraphQL mappings are asserted when those surfaces exist
  (TC-14, Tier 2).
- Error taxonomy gains one permanent, non-retryable code.

## Alternatives considered

- Map to generic `INVALID_INPUT`: rejected — loses operator actionability and
  the pinned-vs-current diagnostics.
- `FAILED_PRECONDITION` on GraphQL: rejected — GraphQL uses payload errors per
  §9.6.
