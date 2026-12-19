# ADR-009: Tier 1 proves the engine through a direct Python interface; gRPC server is Tier 2

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §9 (API), §15 (architecture), §19, Tier 1 exit

## Context

v1.3 defines a gRPC execution service, a GraphQL gateway and a dashboard. The
Tier 1 goal is to prove the engine guarantees (durable checkpoints,
retry/fallback, crash recovery, fencing, fault injection, idempotency) with
executed test evidence. Building and testing the network/API layers before the
engine is trusted would delay the proof and add moving parts.

## Decision

- **Tier 1** exposes the engine as a Python service/API layer invoked directly
  by tests and a small CLI/runner. That layer owns validation, run creation
  (from a registered definition), start/claim, execution, retry/fallback,
  recovery claim, reconciliation, resume, fault-plan registration and queries.
- The integration contract is not hidden: `contracts/proto/agent_execution.proto`
  is authored and frozen as a **contract draft** reflecting the engine
  operations and messages by Tier 1 exit (it is not compiled or served in
  Tier 1).
- **Tier 2** implements the real gRPC server against the proto, then the
  GraphQL gateway and dashboard. Until then no proto compatibility or network
  behaviour is claimed.
- The planned GraphQL schema in v1.3 is likewise Tier 2; its error mapping
  decisions are already recorded in ADR-005.

## Consequences

- Tier 1 tests import the engine package; no network service is required.
- Tier 2's first issue is the gRPC server and contract tests, which must
  follow the frozen draft (or amend it with a recorded decision).
- §9 API-level tests (TC-08, API side of TC-14, GraphQL error shape) are Tier 2
  evidence and are not in the Tier 1 exit checklist.

## Alternatives considered

- Thin gRPC server in Tier 1: rejected — extra contract/transport test surface
  before the engine is proven.
- No contract draft: rejected — Tier 2 would start without an agreed surface.
