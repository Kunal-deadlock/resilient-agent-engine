# ADR-007: Minimum dashboard is the mandatory Tier 2 deliverable

- **Status:** Accepted
- **Date:** 2026-12-18
- **References:** v1.3 §10.1, §10.2, §20, §18, rubric (dashboard 10 pts)

## Context

The specification describes a dashboard spanning a five-screen minimum and
advanced operational tooling (timelines, checkpoint diff, one-click
fault-and-recover, Prometheus/Grafana/OpenTelemetry, `@durable_step` SDK,
comparison benchmark). Delivering everything would delay the core proof and
inflate Tier 2; dropping the dashboard entirely would violate the final
submission.

## Decision

**Minimum required dashboard (Tier 2, mandatory — must be in the final
submission):**

- §10.1 screens: Runs list with status/filter, Run detail (steps, attempts,
  retry/fallback, lease/owner/generation, pinned version, errors), Checkpoints
  view, Fault-injection control, Manual resume control.
- §10.2 badges: run/step status, retry/fallback state, `RECOVERING`, stale
  lease, `PIPELINE_VERSION_INCOMPATIBLE`.
- Manual resume/dead-letter retry wired to the same `resumeExecution` path.
- Fault tester for the supported fault types (gated to non-production).
- Polling refresh every 2–5 s (no WebSocket required); safe output summaries
  that do not expose secrets/full prompts.

**Advanced dashboard (Tier 2 stretch only, ordered after the minimum and after
Tier 2 exit requirements):**

- Event-derived execution timeline, checkpoint diff viewer, one-click
  fault-and-recover button, Prometheus/Grafana/OpenTelemetry dashboards,
  `@durable_step` SDK, §20 comparison benchmark.

If time is short, the minimum dashboard is delivered and the advanced items are
recorded as not done; they are never silently dropped from the claimed scope,
and the minimum is never dropped to make room for advanced items.

## Consequences

- The Tier 2 backlog opens dashboard work as a mandatory item and advanced
  items separately, behind the mandatory item.
- §18 rubric points for advanced monitoring remain at risk if stretch items
  are not delivered; this is reported honestly.
- Tier 1 has no UI; the §10.1 screens are not Tier 1 evidence.

## Alternatives considered

- Full dashboard as one Tier 2 issue: rejected — too large to verify and would
  block Tier 2 exit on stretch features.
- No dashboard: rejected — mandatory per brief and rubric.
