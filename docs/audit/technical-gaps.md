# Technical Gaps — Phase 1 Audit

- **Audit date:** 2026-12-18
- **Baseline:** docs-only repository; zero implementation code
- **Source of truth:** v1.3. All items below are unimplemented and unverified.

> **Historical Phase 1 audit snapshot (2026-12-18).** This document preserves
> the gaps and recommendations recorded at audit time and is not a statement of
> current status. In particular, the Alembic recommendations below were
> superseded by ADR-013 (plain SQL + `psycopg` migration runner), and
> T1-00/T1-01 were implemented later. See `../../README.md` and
> `../implementation/requirement-matrix.md` for current status.

## 1. Critical reliability gaps

Each row is a v1.3 guarantee with **no code and no test evidence**. Design
intent exists in the linked document but must not be mistaken for implementation.

| # | Guarantee | Current state | Risk if left unaddressed | Required evidence | Tier | Task |
|---|---|---|---|---|---|---|
| G1 | Atomic checkpoint transaction (step state + checkpoint + event commit together) | No transaction code or schema | Split-brain state; duplicate work after crash; false “completed” steps | Test crash before/after commit; one checkpoint per success; no step success without checkpoint | 1 | T1-01, T1-05 |
| G2 | SYNC durability only; ASYNC rejected | ADR-001 only | Silent unsupported mode accepted or falsely claimed | Test non-SYNC rejection and checkpoint-before-advance | 1 | T1-02, T1-05 |
| G3 | Lease ownership + heartbeat | No lease columns, claim, or heartbeat | Two workers own one run; lost work, duplicates | Concurrent claim/heartbeat tests; lease expiry behaviour | 1 | T1-04 |
| G4 | Fencing token validation on **every** worker write | No guarded writes; ADR-004 design only | Stale worker commits after recovery; corrupted state | Kill/pause worker, recover, assert stale writes affect 0 rows (TC-12) | 1 | T1-04, T1-09 |
| G5 | Duplicate resume prevention | No claim function | Concurrent resume executes steps twice | TC-07: two resumes, one lease; conflict on active lease | 1 | T1-09, T1-10 |
| G6 | Recovery scanner behaviour | No scanner | Crashed runs never recover; retries wake late/early | Scanner-only recovery test; retry-due dispatch test | 1 | T1-10 |
| G7 | Persisted `next_retry_at` (UTC) | No schema or scheduler | Early retry after restart; lost backoff | TC-13 restart-during-wait test | 1 | T1-01, T1-06 |
| G8 | Primary and fallback idempotency keys | No attempts table or ledger | Duplicate side effects; fallback collides with primary | TC-15; keys persisted before call; distinct primary/fallback; ledger single effect | 1 | T1-02, T1-05, T1-07 |
| G9 | Retry exhaustion → immediate fallback triggers | No policy engine | Infinite retry or missing fallback | TC-04/TC-05 with exact counts and both errors retained | 1 | T1-06, T1-07 |
| G10 | External side-effect reconciliation | No adapter or ledger | Duplicate effect or ambiguous outcome silently accepted | TC-11 crash after effect; ledger lookup; `AMBIGUOUS_EXTERNAL_OUTCOME` when indeterminate | 1 | T1-05, T1-09 |
| G11 | Fault injection + process crash recovery | No fault plans or worker subprocess | Recovery properties untestable; demo unprovable | §12.4 suite with `os._exit`, remaining_count audit, production gate rejection | 1 | T1-08, T1-12 |
| G12 | Pinned pipeline version guard | No pin columns or check | Resume against changed definition; corrupt state | Engine guard test leaves run unchanged; TC-14 remains Tier 2 (ADR-006) | 1 (guard) / 2 (TC-14) | T1-02, T1-09 |

## 2. Structural gaps

| Gap | Impact | Resolution | Tier |
|---|---|---|---|
| No Python project/environment | Nothing can run or be tested | T1-00: `uv`/3.12, settings, pytest, env example, no Docker | 1 |
| No database schema/migrations | Checkpoints, leases, events, idempotency cannot exist | T1-01: tables/constraints/indexes — **historical Alembic recommendation superseded by ADR-013 (plain SQL + `psycopg` runner)** | 1 |
| No domain/policy layer | Retry/classification/version rules undefined in code | T1-02 | 1 |
| No persistence/control interface | No run creation or queries | T1-03 | 1 |
| No worker/claim | No execution | T1-04…T1-10 | 1 |
| No event/log hygiene | Cannot audit transitions; secret-leak risk | T1-11 | 1 |
| No tests | All guarantees unproven | T1-12, T1-13 | 1 |
| No frozen proto draft | Tier 2 contract ambiguous | T1-14 (draft only, not served) | 1 (draft) / 2 (server) |
| No dashboard, gRPC, GraphQL, CI, compose | Final acceptance incomplete | Tier 2 only after Tier 1 exit | 2 |
| No `graphify-out/` | Graph-queries unavailable despite opt-in | Build after audit when approved (writes `graphify-out/`) | housekeeping |
| Untracked `AGENTS.md` | Project rules not committed | Commit when approved | housekeeping |
| No remote/CI | No CI evidence; cannot claim Actions results | User will push later; CI is Tier 2 | 2 |

## 3. Documentation risks (already mitigated in baseline)

- v1.0/v1.1/v1.2 still present; README and matrix mark v1.3 as authoritative.
- §18 24-item final checklist is separated from the Tier 1 exit checklist to
  avoid inflating Tier 1 scope (`docs/implementation/tier-boundaries.md`).
- TC-14/§7.7 versioning intentionally kept in Tier 2 by ADR-006; only the pin
  columns and engine guard land in Tier 1.
- Docker is unusable locally; ADR-012 defines native Postgres and CI service
  container alternatives.
- No exactly-once claim beyond what the mock ledger proves (TC-11 wording).

## 4. Final recommendation — first five implementation tasks

Strictly Tier 1; no Tier 2/3 work.

| Order | Task | Depends on | Deliverable / exit evidence |
|---|---|---|---|
| 1 | **T1-00 Scaffold + env** | — | `uv` Python 3.12 project, package layout, settings, `.env.example`, pytest config, native-Postgres test setup (no Docker); `uv sync` + import + DB connectivity smoke test |
| 2 | **T1-01 Schema + Alembic** — historical recommendation; **superseded by ADR-013** (plain-SQL migration runner; no Alembic) | T1-00 | Tables/constraints/indexes; plain-SQL apply/status with recorded output (original audit suggested `upgrade head` and `downgrade base`/`upgrade head`; ADR-013 is forward-only) |
| 3 | **T1-02 Domain/errors/policy/registry** | T1-00 (parallel with T1-01) | Enums, definition hash/pin, classification, backoff with injectable clock/RNG, SYNC-only + version guard; unit tests |
| 4 | **T1-03 Persistence + control + run creation** | T1-01, T1-02 | Run/steps creation with pin, duplicate-start idempotency, queries; TC-09 integration test |
| 5 | **T1-04 Leases/heartbeat/claim/fencing** | T1-03 | Normal claim, generation token, guarded writes, lease release; concurrency and stale-write tests |

Then proceed to T1-05 (step execution + SYNC checkpoint transaction), T1-06
(retry), T1-07 (fallback), T1-08 (fault injection), T1-09 (recovery claim),
T1-10 (scanner/manual resume), T1-11 (events/logging), T1-12 (test matrix),
T1-13 (chaos report), T1-14 (proto draft), T1-15 (docs/exit evidence).
**Stop condition:** this audit ends here. No implementation is started, and no
Tier 2/3 work is opened.
