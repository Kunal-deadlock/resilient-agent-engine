# ADR-003: Single atomic recovery claim shared by scanner and manual resume

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §6.4 (lease), §9.3 (`resumeExecution`), §9.7, §14.4 (scanner), TC-04, TC-05, TC-10

## Context

v1.3 §9.3 restricts manual resume to runs that are `RECOVERING` with no active
lease, while §6.4/§14.4 require the background scanner to recover runs that
are still `RUNNING` (or `RETRYING`) with an expired lease. Applying §9.3
literally would make manual resume almost useless, because the scanner is the
first thing to move a crashed run into `RECOVERING`. Conversely, if scanner
and operator run independently, they could both recover the same run and
double-execute work.

## Decision

There is **one** function, `claim_run_for_recovery(run_id, actor, owner_id,
lease_ttl)`, used by the scanner, by `resumeExecution`, and by the operator
dashboard. Its eligibility predicate is:

```sql
status IN ('RUNNING', 'RECOVERING', 'RETRYING')
AND (lease_expires_at IS NULL OR lease_expires_at < now())
AND EXISTS (<unfinished step: status NOT IN ('SUCCEEDED','FALLBACK_SUCCEEDED','SKIPPED')>)
```

Claiming is a single SQL statement (CTE + `FOR UPDATE SKIP LOCKED`):

1. Select eligible candidate(s) `FOR UPDATE SKIP LOCKED` (scanner: limit N,
   oldest expired first; manual: the single `run_id` without skip-locked
   fallback — if locked, conflict).
2. `UPDATE execution_runs` set `status = 'RECOVERING'`, `lease_owner = :owner`,
   `lease_expires_at = now() + :lease_ttl`, `lease_heartbeat_at = now()`,
   `lease_generation = lease_generation + 1`, `resume_count = resume_count + 1`.
3. Insert an `execution_events` row (`RUN_RECOVERY_CLAIMED`, actor, token).
4. Commit. Return the new generation (fencing token).

Rules:

- A run whose lease is live (`lease_expires_at >= now()` with a non-null
  owner) is **not** claimable; the caller receives a **conflict** error. Two
  concurrent resumers: exactly one wins on the row lock; the loser sees the
  fresh live lease and conflicts.
- `resume_count` counts successful recovery claims (leases issued), not HTTP
  calls.
- The claimant then runs reconciliation under that lease and either resumes
  execution (`RECOVERING → RUNNING`) or fails the run
  (`AMBIGUOUS_EXTERNAL_OUTCOME`).
- The scanner calls the same function; it does not have a separate code path.
- Terminal runs (`COMPLETED`, `FAILED`, and reserved `PAUSED`/`CANCELLED`) are
  never eligible.

## Consequences

- §9.3's "RECOVERING with expired lease" is read as one of the eligible
  states, not an exhaustive condition (resolves the §9.3/§9.7 circularity).
- Manual resume of a crashed run currently `RUNNING` with an expired lease is
  valid and uses the same fencing generation as scanner recovery.
- Tests: double claim leaves one winner; active lease yields conflict; claim
  only touches eligible runs; terminal runs untouched.

## Alternatives considered

- Scanner marks `RECOVERING` in one step and a separate worker claims later:
  rejected — an intermediate state with no owner and no lease token makes
  fencing ambiguous.
- Separate manual-resume SQL: rejected — divergence between the two paths is
  exactly the bug class this ADR prevents.
