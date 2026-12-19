# ADR-003: Single atomic recovery claim shared by scanner and manual resume

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §6.4 (lease), §8.6 (dispatch and recovery), §9.3 (`resumeExecution`), §9.7, §14.4 (scanner), TC-06, TC-07, TC-11, TC-12

## Context

v1.3 §8.6 assigns due `QUEUED` and `RETRYING` runs to the normal dispatcher
claim, while the recovery scanner handles expired `RUNNING` leases and
unowned `RECOVERING` runs. v1.3 §9.3 restricts manual resume to runs that are
`RECOVERING` with no active lease; §9.7 makes clear that resume is recovery,
not a blanket retry, and permanent `FAILED` runs are terminal. Applying §9.3
literally would make manual resume almost useless, because the scanner is the
first thing to move a crashed run into `RECOVERING`. Conversely, if scanner
and operator run independently, they could both recover the same run and
double-execute work.

## Decision

There is **one** function, `claim_run_for_recovery(run_id, actor, owner_id,
lease_ttl)`, used by the scanner, by `resumeExecution`, and by the operator
dashboard. Eligibility is limited to an expired `RUNNING` lease or a
`RECOVERING` run with no active lease (unowned or previous lease expired);
`RETRYING` is not recovery-eligible. The predicate is:

```sql
(
    (status = 'RUNNING'
        AND lease_expires_at IS NOT NULL
        AND lease_expires_at < now())
    OR
    (status = 'RECOVERING'
        AND (lease_owner IS NULL OR lease_expires_at < now()))
)
AND EXISTS (<unfinished step: status NOT IN ('SUCCEEDED','FALLBACK_SUCCEEDED','SKIPPED')>)
```

Due `RETRYING` runs are claimed by the normal dispatcher path (v1.3 §8.6), not
by `claim_run_for_recovery`, and do not enter recovery reconciliation.

Claiming is a single SQL statement (CTE + `FOR UPDATE SKIP LOCKED`):

1. Select eligible candidate(s) `FOR UPDATE SKIP LOCKED` (scanner: limit N,
   oldest expired first; manual: the single `run_id` without skip-locked
   fallback — if locked, conflict).
2. `UPDATE execution_runs` set `status = 'RECOVERING'`, `lease_owner = :owner`,
   `lease_expires_at = now() + :lease_ttl`, `last_heartbeat_at = now()`,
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
- The recovery scanner calls the same function only for expired `RUNNING`
  leases and eligible `RECOVERING` runs; it does not claim due `RETRYING`
  runs (those belong to the normal dispatcher).
- Terminal runs (`COMPLETED`, `FAILED`, and reserved `PAUSED`/`CANCELLED`) are
  never eligible.

## Consequences

- §9.3's "RECOVERING with expired or absent lease" is one eligible state, not
  an exhaustive condition (resolves the §9.3/§9.7 circularity).
- Manual resume of a crashed run currently `RUNNING` with an expired lease is
  valid and uses the same fencing generation as scanner recovery. Manual
  resume is recovery, not a blanket retry; permanent `FAILED` runs remain
  terminal.
- Due `RETRYING` runs stay on the normal dispatcher/backoff path and never
  enter recovery reconciliation.
- Tests: double claim leaves one winner; active lease yields conflict; claim
  only touches eligible runs; `RETRYING` and terminal runs untouched.

## Alternatives considered

- Scanner marks `RECOVERING` in one step and a separate worker claims later:
  rejected — an intermediate state with no owner and no lease token makes
  fencing ambiguous.
- Separate manual-resume SQL: rejected — divergence between the two paths is
  exactly the bug class this ADR prevents.
