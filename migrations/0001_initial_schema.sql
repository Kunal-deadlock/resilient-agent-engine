-- 0001_initial_schema.sql
-- Tier 1 persistence schema for the AI Agent Execution Management & Recovery System.
-- v1.3 §7.2 table/column names are authoritative; additions come from ADR-001/002/004/005/008/010/011/013.
--
-- Invariants documented here (enforced by application transactions in later tasks, not solely by DDL):
--   * pipeline_definitions rows are immutable; runs/checkpoints pin pipeline_version + hash.
--   * attempt idempotency_key = "{run_id}:{step_key}:{action_kind}" (PRIMARY/FALLBACK), never an attempt number.
--   * client_idempotency_key is globally unique in the initial release (no tenant/client scope yet).
--   * Workers must guard every write with lease_owner, lease_generation and lease_expires_at > now().
--   * A RETRYING run's due time is execution_steps.next_retry_at on its current_step_key step.
--   * execution_checkpoints and execution_events are append-only.

CREATE TABLE pipeline_definitions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (length(btrim(name)) > 0),
    version TEXT NOT NULL CHECK (length(btrim(version)) > 0),
    definition_hash TEXT NOT NULL CHECK (definition_hash ~ '^[0-9a-f]{64}$'),
    definition_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pipeline_definitions_name_version_key UNIQUE (name, version)
);

CREATE TABLE execution_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id UUID NOT NULL REFERENCES pipeline_definitions(id) ON DELETE RESTRICT,
    pipeline_version TEXT NOT NULL CHECK (length(btrim(pipeline_version)) > 0),
    pipeline_definition_hash TEXT NOT NULL CHECK (pipeline_definition_hash ~ '^[0-9a-f]{64}$'),
    client_idempotency_key TEXT CHECK (
        client_idempotency_key IS NULL OR length(btrim(client_idempotency_key)) > 0
    ),
    status TEXT NOT NULL DEFAULT 'QUEUED' CHECK (
        status IN ('QUEUED', 'RUNNING', 'RETRYING', 'PAUSED', 'RECOVERING', 'FAILED', 'COMPLETED', 'CANCELLED')
    ),
    durability_mode TEXT NOT NULL DEFAULT 'SYNC' CHECK (durability_mode = 'SYNC'),
    current_step_key TEXT,
    version BIGINT NOT NULL DEFAULT 0 CHECK (version >= 0),
    next_checkpoint_sequence BIGINT NOT NULL DEFAULT 1 CHECK (next_checkpoint_sequence >= 1),
    resume_count INTEGER NOT NULL DEFAULT 0 CHECK (resume_count >= 0),
    input_json JSONB,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    failure_code TEXT,
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    last_heartbeat_at TIMESTAMPTZ,
    lease_generation BIGINT NOT NULL DEFAULT 0 CHECK (lease_generation >= 0),
    needs_operator_attention BOOLEAN NOT NULL DEFAULT FALSE,
    attention_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT execution_runs_client_idempotency_key_key UNIQUE (client_idempotency_key),
    CONSTRAINT execution_runs_lease_pair_check CHECK (
        (lease_owner IS NULL) = (lease_expires_at IS NULL)
    )
);

CREATE INDEX idx_execution_runs_pipeline ON execution_runs (pipeline_id);
CREATE INDEX idx_execution_runs_claim_queue ON execution_runs (status, created_at)
    WHERE status IN ('QUEUED', 'RETRYING');
CREATE INDEX idx_execution_runs_expired_lease ON execution_runs (lease_expires_at)
    WHERE status IN ('RUNNING', 'RETRYING', 'RECOVERING');

CREATE TABLE execution_steps (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES execution_runs(id) ON DELETE RESTRICT,
    step_key TEXT NOT NULL CHECK (length(btrim(step_key)) > 0),
    step_order INTEGER NOT NULL CHECK (step_order >= 0),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN ('PENDING', 'RUNNING', 'RETRYING', 'SUCCEEDED', 'FALLBACK_SUCCEEDED', 'FAILED', 'SKIPPED', 'INTERRUPTED')
    ),
    current_action_kind TEXT NOT NULL DEFAULT 'PRIMARY' CHECK (current_action_kind IN ('PRIMARY', 'FALLBACK')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    fallback_count INTEGER NOT NULL DEFAULT 0 CHECK (fallback_count BETWEEN 0 AND 1),
    input_json JSONB,
    output_json JSONB,
    error_code TEXT,
    error_summary TEXT,
    next_retry_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    CONSTRAINT execution_steps_run_key_key UNIQUE (run_id, step_key),
    CONSTRAINT execution_steps_run_order_key UNIQUE (run_id, step_order),
    CONSTRAINT execution_steps_attempt_budget_check CHECK (attempt_count <= max_attempts)
);

CREATE INDEX idx_execution_steps_run_status ON execution_steps (run_id, status);
CREATE INDEX idx_execution_steps_due_retry ON execution_steps (next_retry_at)
    WHERE status = 'RETRYING' AND next_retry_at IS NOT NULL;

CREATE TABLE execution_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    step_id UUID NOT NULL REFERENCES execution_steps(id) ON DELETE RESTRICT,
    action_kind TEXT NOT NULL CHECK (action_kind IN ('PRIMARY', 'FALLBACK')),
    attempt_number INTEGER NOT NULL CHECK (attempt_number >= 1),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    outcome TEXT NOT NULL DEFAULT 'STARTED' CHECK (
        outcome IN ('STARTED', 'SUCCEEDED', 'FAILED', 'INTERRUPTED_UNKNOWN')
    ),
    error_code TEXT,
    safe_error_summary TEXT,
    idempotency_key TEXT NOT NULL CHECK (length(btrim(idempotency_key)) > 0),
    duration_ms INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    CONSTRAINT execution_attempts_step_action_number_key UNIQUE (step_id, action_kind, attempt_number),
    CONSTRAINT execution_attempts_outcome_finished_check CHECK (
        (outcome = 'STARTED' AND finished_at IS NULL)
        OR (outcome <> 'STARTED' AND finished_at IS NOT NULL)
    )
);

CREATE INDEX idx_execution_attempts_step ON execution_attempts (step_id, started_at);
CREATE INDEX idx_execution_attempts_idempotency_key ON execution_attempts (idempotency_key);

CREATE TABLE execution_checkpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES execution_runs(id) ON DELETE RESTRICT,
    step_key TEXT NOT NULL CHECK (length(btrim(step_key)) > 0),
    step_order INTEGER NOT NULL CHECK (step_order >= 0),
    run_sequence BIGINT NOT NULL CHECK (run_sequence >= 1),
    checkpoint_type TEXT NOT NULL CHECK (length(btrim(checkpoint_type)) > 0),
    status TEXT NOT NULL CHECK (length(btrim(status)) > 0),
    input_snapshot JSONB,
    output_snapshot JSONB,
    attempt_number INTEGER NOT NULL CHECK (attempt_number >= 1),
    next_step_key TEXT,
    idempotency_key TEXT NOT NULL CHECK (length(btrim(idempotency_key)) > 0),
    pipeline_version TEXT NOT NULL CHECK (length(btrim(pipeline_version)) > 0),
    pipeline_definition_hash TEXT NOT NULL CHECK (pipeline_definition_hash ~ '^[0-9a-f]{64}$'),
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT execution_checkpoints_run_sequence_key UNIQUE (run_id, run_sequence),
    CONSTRAINT execution_checkpoints_step_success_fields_check CHECK (
        checkpoint_type <> 'STEP_SUCCESS'
        OR (
            step_key IS NOT NULL
            AND length(btrim(step_key)) > 0
            AND step_order IS NOT NULL
            AND step_order >= 0
        )
    )
);

CREATE INDEX idx_execution_checkpoints_run_step ON execution_checkpoints (run_id, step_key);

CREATE TABLE execution_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES execution_runs(id) ON DELETE RESTRICT,
    step_key TEXT,
    event_type TEXT NOT NULL CHECK (length(btrim(event_type)) > 0),
    actor TEXT NOT NULL CHECK (actor IN ('worker', 'scanner', 'operator', 'system')),
    lease_generation BIGINT CHECK (lease_generation IS NULL OR lease_generation >= 0),
    message TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_execution_events_run_timeline ON execution_events (run_id, created_at, id);

CREATE TABLE fault_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES execution_runs(id) ON DELETE RESTRICT,
    step_key TEXT NOT NULL CHECK (length(btrim(step_key)) > 0),
    failure_type TEXT NOT NULL CHECK (
        failure_type IN (
            'API_TIMEOUT',
            'BAD_TOOL_RESPONSE',
            'CONNECTION_RESET',
            'PROCESS_CRASH_AFTER_CHECKPOINT',
            'PROCESS_CRASH_DURING_STEP',
            'FALLBACK_FAILURE',
            'SIDE_EFFECT_COMMIT_GAP'
        )
    ),
    fail_on_attempt INTEGER CHECK (fail_on_attempt IS NULL OR fail_on_attempt >= 1),
    remaining_count INTEGER NOT NULL DEFAULT 1 CHECK (remaining_count >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    consumed_at TIMESTAMPTZ
);

CREATE INDEX idx_fault_plans_pending ON fault_plans (run_id, step_key)
    WHERE consumed_at IS NULL AND remaining_count > 0;

CREATE TABLE mock_tool_effects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key TEXT NOT NULL CHECK (length(btrim(idempotency_key)) > 0),
    step_key TEXT NOT NULL CHECK (length(btrim(step_key)) > 0),
    action_kind TEXT NOT NULL CHECK (action_kind IN ('PRIMARY', 'FALLBACK')),
    result_json JSONB NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT mock_tool_effects_idempotency_key_key UNIQUE (idempotency_key)
);
