# Architecture Decision Records

Each ADR records a decision that constrains the implementation. Decisions are
binding until superseded by a later ADR that names the one it replaces.

Date of initial decisions: 2026-12-18.

| ADR | Title | Primary v1.3 references |
|---|---|---|
| [ADR-001](ADR-001-sync-only-durability.md) | SYNC-only durability in the current scope | §7.6, §19 |
| [ADR-002](ADR-002-idempotency-key-format.md) | Idempotency key format | §7.4, TC-15 |
| [ADR-003](ADR-003-atomic-recovery-claim.md) | Single atomic recovery claim shared by scanner and manual resume | §6.4, §8.6, §9.3, §9.7, §14.4, TC-06, TC-07, TC-11, TC-12 |
| [ADR-004](ADR-004-run-state-and-lease-transitions.md) | Run-state transitions and lease/fencing rules | §6.1, §6.4, §8.6, TC-07 |
| [ADR-005](ADR-005-unsafe-resume-error-mapping.md) | Unsafe-resume compatibility error mapping | §7.7, §9.6, TC-14 |
| [ADR-006](ADR-006-versioning-tier.md) | Pipeline version pinning storage in Tier 1, TC-14 behaviour in Tier 2 | §7.5, §7.7, TC-14 |
| [ADR-007](ADR-007-dashboard-minimum-vs-advanced.md) | Minimum dashboard is the mandatory Tier 2 deliverable | §10.1, §10.2, §20 |
| [ADR-008](ADR-008-initial-workload.md) | Sequential four-step deterministic mock pipeline as initial workload | §4, §12.4 |
| [ADR-009](ADR-009-contract-and-grpc-placement.md) | Tier 1 proves the engine through a direct Python interface; gRPC server is Tier 2 | §9, §15 |
| [ADR-010](ADR-010-interrupted-attempt-budget.md) | Interrupted attempt consumes an attempt from the budget | §8.3, §8.6 |
| [ADR-011](ADR-011-persisted-fault-plans.md) | Fault injection via persisted `fault_plans` rows | §12.4, §16.1 |
| [ADR-012](ADR-012-local-postgres-without-docker.md) | Local PostgreSQL without Docker | §15, environment audit |
| [ADR-013](ADR-013-plain-sql-persistence.md) | Plain SQL and psycopg with a minimal migration runner | §7.2, §11.1, §17.2 |
