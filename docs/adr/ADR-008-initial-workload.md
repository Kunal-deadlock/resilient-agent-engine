# ADR-008: Sequential four-step deterministic mock pipeline as initial workload

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §4 (workload), §12.4 (proof of recovery), §18

## Context

Recovery proofs need a workload that makes side effects countable, deterministic
and attributable to steps so that resumed runs can be compared exactly. The
specification's example workload is a short sequential pipeline. More complex
workloads (branches, parallel steps, long external waits) are not needed to
prove the engine and would enlarge the recovery matrix.

## Decision

The initial (and only Tier 1) workload is a sequential, deterministic mock
pipeline registered with a pinned version and definition hash:

1. `collect_context`
2. `call_model`
3. `validate_result`
4. `store_result`

Rules:

- The fake tool adapter is deterministic: given the same idempotency key and
  canonical input it produces the same output and records an effect exactly
  once in the mock ledger (unique on `idempotency_key`).
- Each step records an invocation counter (attempts and applied effects) so
  chaos proofs can show e.g. primary executions vs applied effects, and that a
  resumed run does not duplicate `store_result`.
- The pipeline definition is fixed at registration; runs pin its version/hash
  (ADR-006).
- The workload supports all fault types in §12.4 via ADR-011.
- Parallel steps, fan-out, human-in-the-loop, and real model/tool integrations
  are out of scope for Tier 1 and are not required by §18.

## Consequences

- Chaos tests compare deterministic expected vs actual ledgers.
- Recovery tests can assert completed steps are skipped and the interrupted
  step is resolved before `store_result` runs.
- A pipeline with branching remains possible by the data model but untested.

## Alternatives considered

- LLM-dependent workload: rejected — non-deterministic outputs and network
  flakiness make proofs hard to interpret and repeat.
- Parallel-step pipeline: rejected — larger state/fencing surface without
  additional proof value for the core guarantees.
