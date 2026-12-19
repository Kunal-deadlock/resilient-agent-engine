# Tier Boundaries and Gate Rules

Tiering follows v1.3 §19 and the project brief, with decisions recorded in
`docs/adr/`. Tier 1 must be proven with executed evidence before Tier 2 opens;
Tier 2 must pass before Tier 3 opens. This document is normative for scope
control.

## 1. Scope by tier

### Tier 1 — Execution engine proof (current, in progress)

**In scope**

- Python engine on PostgreSQL (SYNC durability only, ADR-001): pipeline
  registration with pinned version/hash, run creation, sequential step
  execution, one checkpoint per completed step, run/step/attempt states.
- Leases with `lease_generation` fencing guard on every worker write; normal
  claim; heartbeat; lease release for backoff.
- Shared atomic recovery claim `claim_run_for_recovery` for scanner and manual
  resume (ADR-003), reconciliation, crash handling (ADR-010), scanner loop and
  retry-due dispatch.
- Retry with classification, full jitter, cap, Retry-After; primary→fallback
  switching with distinct idempotency key; dual-error retention.
- Idempotency key `run_id:step_key:action_kind` persisted per attempt (ADR-002).
- Persisted fault injection with environment gating (ADR-011) and deterministic
  mock 4-step workload (ADR-008).
- Direct Python control interface (ADR-009), persisted event history, structured
  logs/redaction, `.env.example`, local Postgres setup without Docker
  (ADR-012).
- Tests: TC-01…07, 09…13, TC-15, engine-level TC-08 gate, §12.4 fault suite,
  seeded chaos run set with report (500-run target per §12.4, reported as
  target until measured), stale-worker fencing proof.
- Contract artefact: `contracts/proto/agent_execution.proto` as **draft**,
  frozen at Tier 1 exit (ADR-009).
- Documentation sync and Tier 1 exit evidence.

**Out of scope (not started until Tier 1 exit passes)**

- gRPC server, GraphQL gateway, any network API, authentication.
- Dashboard/UI of any kind (including the mandatory minimum dashboard).
- TC-14 and §7.7 API/UI compatibility behaviour (engine guard is built, full
  behaviour and test are Tier 2 — ADR-006).
- GitHub remote/CI results, `docker-compose.yml`.
- ASYNC durability, `@durable_step` SDK, real LLM/tool adapters, parallel or
  branching workflow execution.

### Tier 2 — Service surfaces, mandatory dashboard, versioning

Opened only after Tier 1 exit. Ordered candidates (issues opened then, not
now):

1. **gRPC server** implementing the frozen proto, with contract/integration
   tests (first Tier 2 issue, ADR-009).
2. **GraphQL gateway** (queries/mutations per v1.3 §9.2, payload error shape,
   `PIPELINE_VERSION_INCOMPATIBLE` mapping, ADR-005) with tests.
3. **Minimum dashboard — mandatory final deliverable** (ADR-007): §10.1 five
   screens, §10.2 badges, manual resume, fault tester, 2–5 s polling, safe
   summaries; browser-verified demo. It must not be dropped for stretch items.
4. **Versioning / TC-14 / §7.7**: compatibility policy, API/UI evidence across
   gRPC/GraphQL/dashboard; API side of TC-08.
5. **Packaging/CI (best effort, remote-dependent):** `docker-compose.yml`,
   GitHub Actions workflow with `postgres:17` service container; CI evidence
   only once a remote exists and the workflow actually runs.
6. **Tier 2 stretch, only after items 1–5:** event timeline view, checkpoint
   diff, one-click fault-and-recover, Prometheus/Grafana/OpenTelemetry
   integration, §20 comparison benchmark.

### Tier 3 — Deferred extensions

- ASYNC durability (§7.6), `@durable_step` SDK, deeper external integrations,
  advanced distributed scaling. Requires Tier 2 exit and a new ADR per feature.

## 2. Gate rules

1. **No Tier 2 code, dependency or issue work until every Tier 1 exit criterion
   (E1–E9) is ticked with executed evidence** from the same commit/build that
   is recorded. "Looks done" and untested claims do not count.
2. **No Tier 3 work before Tier 2 exit.**
3. A criterion fails if its evidence command was not run, failed, or was run
   against a different code state.
4. **Change control:** scope changes to a tier, or to any ADR, require a new or
   superseding ADR stating what changed and why, and an update to this document
   / the matrix / the backlog. ADRs are binding until superseded.
5. TC-14 and §7.7 application versioning stay in Tier 2 unless an ADR
   explicitly promotes them (none has). TC-15 is Tier 1.
6. The §18 final-acceptance checklist (24 items) is the **overall** end
   checklist for the finished project and is tracked separately. It is **not**
   the Tier 1 definition of done; many §18 items depend on Tier 2 API/UI.
   Tier 1 completion is judged only by E1–E9 below.
7. No deletion or overwrite of existing project modules or spec documents; the
   four specification `.docx` files remain the historical record with v1.3 as
   authority.

## 3. Tier 1 exit checklist (separate from §18)

Each item is ticked in T1-15 only when its evidence is recorded (command,
output, commit, date). `[ ]` = not yet met.

- [ ] **E1 — Schema.** The plain-SQL migration runner (ADR-013) applies all
  migrations to a clean `agent_execution_test` database and a re-run is a
  no-op; schema tests assert key constraints (lease columns,
  `durability_mode` CHECK `SYNC`, globally unique nullable client idempotency
  key, unique idempotency ledger, unique `(run_id, run_sequence)` checkpoints,
  attempt key/action columns, seven v1.3 §11.1 fault types) and indexes.
- [ ] **E2 — Test-case matrix.** Automated tests pass against real PostgreSQL
  for **TC-01, TC-02, TC-03, TC-04, TC-05, TC-06, TC-07, TC-09, TC-10, TC-11,
  TC-12, TC-13 and TC-15**. TC-14 and API-level TC-08 are Tier 2 and not
  claimed here. (TC-08 engine-level gate is tested in T1-12.)
- [ ] **E3 — §12.4 fault suite.** Tests cover worker kill (`os._exit`/
  termination), crash before and after checkpoint commit, timeout, malformed
  response, 429 with Retry-After, and double resume with both an active lease
  and an expired lease. All pass.
- [ ] **E4 — Seeded chaos report.** A seeded, re-runnable chaos harness runs
  the mock pipeline with real worker processes over the §12.4 fault mix; the
  committed report states seed, achieved vs target run count (target 500),
  outcomes, recovery counts, unhandled errors and duration. A demo recording
  is produced from the same build as the report.
- [ ] **E5 — Stale-worker fencing proof.** Test/chaos evidence shows a
  recovered run obtained a higher `lease_generation` and every attempted write
  by the stale worker was rejected (0 rows, no state/checkpoint/ledger change).
- [ ] **E6 — Idempotency proof.** TC-11 and TC-15 evidence shows stable key per
  run/step/action across retries, replays and ownership changes, distinct
  fallback key, and at most one applied effect per key in the mock ledger. The
  docs claim no stronger guarantee than the tested ledger/reconciliation
  behaviour (no general exactly-once claim).
- [ ] **E7 — Engine-level safety refusals.** Tests show: non-SYNC durability
  mode rejected; fault-plan registration rejected when the gate is off or in
  production; duplicate start with the same key returns the existing run;
  pinned-version guard raises `PIPELINE_VERSION_INCOMPATIBLE` and leaves the
  run unchanged.
- [ ] **E8 — Contract and docs.** `contracts/proto/agent_execution.proto` draft
  committed and reviewed against v1.3 §9; README, architecture, matrix, backlog
  and known-limitations updated; event/redaction evidence recorded.
- [ ] **E9 — Reproducible local run.** Documented setup works from a clean
  checkout on the current machine without Docker using native PostgreSQL 18.7
  (the ephemeral PG17 cluster option is deferred per ADR-012); the documented
  command reproduces the Tier 1 test suite green with output recorded.
  GitHub/CI is explicitly not part of this criterion until a remote exists.

**Tier 1 is complete only when E1–E9 are all ticked.** Then, and only then,
Tier 2 issues may be opened, starting with the gRPC server.

## 4. v1.3 §18 and tier mapping (summary)

v1.3 §18 lists 24 final-acceptance items for the overall project (including
API, gRPC, dashboard, documentation, rubric and stretch items). They are
grouped here by the tier where they become deliverable:

- **Engine-related items** (durable checkpoints, retry/fallback, recovery,
  lease/fencing, idempotency, fault injection, core tests): proven in Tier 1
  via E1–E9; final claim only when the overall checklist closes.
- **API/service/UI items** (gRPC, GraphQL, dashboard, manual resume UI, fault
  tester UI, versioning/TC-14): Tier 2.
- **Advanced/stretch items** (timeline, diff, monitoring stack, SDK, benchmark):
  Tier 2 stretch or Tier 3 as listed above; reported honestly if not done.

The exact §18 item-by-item status is maintained in the Tier 1 exit report and
final README once Tier 2 begins; it is not used as Tier 1's gate.

## 5. Current status

| Tier | Status |
|---|---|
| Phase 1 audit | Done — greenfield, all requirements "None" (`requirement-matrix.md`) |
| Phase 2 architecture + ADRs | Done — `architecture.md`, ADR-001…013 |
| Phase 3 Tier 1 backlog | Drafted — T1-00…T1-15 + TC-15 (`tier-1-backlog.md`) |
| Tier 1 implementation | **In progress** — T1-01 committed (`6f9f27c`); T1-00 foundation implemented and tested in the working tree, awaiting baseline commit; T1-02 onward not started |
| Tier 2 | Blocked by Tier 1 exit (E1–E9) |
| Tier 3 | Blocked by Tier 2 exit |
