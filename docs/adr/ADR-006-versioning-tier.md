# ADR-006: Pipeline version pinning storage in Tier 1, TC-14 behaviour in Tier 2

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §7.5 (pipeline pinning), §7.7 (unsafe resume), TC-14, §19 Tier 2

## Context

v1.3 §7.5 requires each run to pin the pipeline version it started with, and
§7.7/TC-14 require incompatible resume to fail safely. Full version
compatibility policy (which changes are compatible, migration path, API
evidence) depends on pipeline registry/API surfaces that belong to Tier 2. The
project brief says to keep TC-14 in Tier 2 unless an ADR promotes it.

## Decision

- **Tier 1** persists and exposes the pin: `execution_runs.pipeline_version`
  (semver or integer), `pipeline_definition_hash` (SHA-256 of canonical JSON of
  the registered definition), and the definition/step schema used to create
  steps. Runs are created from a registered definition and never re-read the
  "latest" definition to execute.
- **Tier 2** owns the full §7.7/TC-14 contract: compatibility classification
  rule, API error surfaces (ADR-005), dashboard labelling, and the TC-14 test
  matrix across gRPC/GraphQL/UI.
- Tier 1 does implement the engine-layer version check on resume/retry
  (compare pinned hash/version with registry; raise
  `PipelineVersionIncompatible`, ADR-005) and unit-tests the engine error and
  that the run is unchanged — this is a building block, not TC-14 sign-off.
- TC-14 itself and §7.7 application versioning remain **Tier 2** exit items.

## Consequences

- Tier 1 migration includes the pin columns from day one, avoiding a later
  backfill for runs created earlier.
- TC-14 is not in the Tier 1 exit checklist; the Tier 1 exit checklist records
  the pin columns and engine guard as done.

## Alternatives considered

- Promote all of TC-14 to Tier 1: rejected by project instruction unless an
  ADR promotes it; API evidence is impossible in Tier 1 (ADR-009).
- Skip pin columns in Tier 1: rejected — would require migrating existing runs
  later.
