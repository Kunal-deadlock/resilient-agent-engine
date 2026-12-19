"""Schema constraint tests against a migrated ``agent_execution_test`` database."""

from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    RestrictViolation,
    UniqueViolation,
)
from psycopg.types.json import Jsonb

HASH = "a" * 64


@pytest.fixture
def conn(migrated_db: str):
    with psycopg.connect(migrated_db, autocommit=True) as connection:
        yield connection


def _insert(conn: psycopg.Connection, table: str, returning: str = "id", **values):
    columns = ", ".join(values)
    placeholders = ", ".join(["%s"] * len(values))
    adapted = [
        Jsonb(value) if isinstance(value, (dict, list)) else value
        for value in values.values()
    ]
    row = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) RETURNING {returning}",
        adapted,
    ).fetchone()
    return row[0] if returning != "*" else row


def expect_violation(conn: psycopg.Connection, error: type[Exception], sql: str, params=()):
    with pytest.raises(error):
        with conn.transaction():
            conn.execute(sql, params)


def make_pipeline(conn, name: str = "pipeline", version: str = "1", **overrides) -> str:
    values = {
        "name": name,
        "version": version,
        "definition_hash": HASH,
        "definition_json": {},
    }
    values.update(overrides)
    return _insert(conn, "pipeline_definitions", **values)


def make_run(conn, pipeline_id: str, **overrides) -> str:
    values = {
        "pipeline_id": pipeline_id,
        "pipeline_version": "1",
        "pipeline_definition_hash": HASH,
    }
    values.update(overrides)
    return _insert(conn, "execution_runs", **values)


def make_step(conn, run_id: str, step_key: str = "step_1", step_order: int = 0, **overrides) -> str:
    values = {"run_id": run_id, "step_key": step_key, "step_order": step_order}
    values.update(overrides)
    return _insert(conn, "execution_steps", **values)


def make_attempt(conn, step_id: str, **overrides) -> str:
    values = {
        "step_id": step_id,
        "action_kind": "PRIMARY",
        "attempt_number": 1,
        "idempotency_key": "key-primary-1",
    }
    values.update(overrides)
    return _insert(conn, "execution_attempts", **values)


def test_valid_full_chain_and_defaults(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id, client_idempotency_key="client-1")
    step_id = make_step(conn, run_id, status="RUNNING", attempt_count=1)
    attempt_id = make_attempt(conn, step_id, idempotency_key=f"{run_id}:step_1:PRIMARY")
    checkpoint_id = _insert(
        conn,
        "execution_checkpoints",
        run_id=run_id,
        step_key="step_1",
        step_order=0,
        run_sequence=1,
        checkpoint_type="STEP_SUCCESS",
        status="COMMITTED",
        attempt_number=1,
        idempotency_key=f"{run_id}:step_1:PRIMARY",
        pipeline_version="1",
        pipeline_definition_hash=HASH,
    )
    event_id = _insert(
        conn,
        "execution_events",
        run_id=run_id,
        step_key="step_1",
        event_type="STEP_SUCCEEDED",
        actor="worker",
    )
    fault_id = _insert(
        conn,
        "fault_plans",
        run_id=run_id,
        step_key="step_1",
        failure_type="API_TIMEOUT",
        fail_on_attempt=1,
    )
    effect_id = _insert(
        conn,
        "mock_tool_effects",
        idempotency_key=f"{run_id}:step_1:PRIMARY",
        step_key="step_1",
        action_kind="PRIMARY",
        result_json={"ok": True},
    )

    run = conn.execute(
        "SELECT status, durability_mode, lease_generation, resume_count, "
        "needs_operator_attention, version, next_checkpoint_sequence "
        "FROM execution_runs WHERE id = %s",
        (run_id,),
    ).fetchone()
    assert run == ("QUEUED", "SYNC", 0, 0, False, 0, 1)
    assert attempt_id == conn.execute(
        "SELECT id FROM execution_attempts WHERE step_id = %s", (step_id,)
    ).fetchone()[0]
    assert conn.execute(
        "SELECT outcome, finished_at FROM execution_attempts WHERE id = %s", (attempt_id,)
    ).fetchone() == ("STARTED", None)
    assert conn.execute(
        "SELECT checkpoint_type, step_order FROM execution_checkpoints WHERE id = %s",
        (checkpoint_id,),
    ).fetchone() == ("STEP_SUCCESS", 0)
    assert conn.execute(
        "SELECT event_type FROM execution_events WHERE id = %s", (event_id,)
    ).fetchone()[0] == "STEP_SUCCEEDED"
    assert conn.execute(
        "SELECT remaining_count, consumed_at FROM fault_plans WHERE id = %s", (fault_id,)
    ).fetchone() == (1, None)
    assert conn.execute(
        "SELECT result_json FROM mock_tool_effects WHERE id = %s", (effect_id,)
    ).fetchone()[0] == {"ok": True}


def test_pipeline_name_version_unique(conn) -> None:
    make_pipeline(conn, name="p", version="1")
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO pipeline_definitions (name, version, definition_hash, definition_json) "
        "VALUES ('p', '1', %s, '{}'::jsonb)",
        (HASH,),
    )
    make_pipeline(conn, name="p", version="2")


def test_definition_hash_must_be_sha256_hex(conn) -> None:
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO pipeline_definitions (name, version, definition_hash, definition_json) "
        "VALUES ('p', '1', 'not-a-hash', '{}'::jsonb)",
    )


def test_run_pipeline_fk_required(conn) -> None:
    expect_violation(
        conn,
        ForeignKeyViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash) "
        "VALUES (%s, '1', %s)",
        (str(uuid.uuid4()), HASH),
    )


def test_durability_mode_is_sync_only(conn) -> None:
    pipeline_id = make_pipeline(conn)
    make_run(conn, pipeline_id, durability_mode="SYNC")
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash, durability_mode) "
        "VALUES (%s, '1', %s, 'ASYNC')",
        (pipeline_id, HASH),
    )


@pytest.mark.parametrize(
    "column,value",
    [
        ("status", "UNKNOWN"),
        ("lease_generation", -1),
        ("resume_count", -1),
        ("version", -1),
        ("next_checkpoint_sequence", 0),
    ],
)
def test_run_check_constraints(conn, column, value) -> None:
    pipeline_id = make_pipeline(conn)
    sql = (
        "INSERT INTO execution_runs "
        f"(pipeline_id, pipeline_version, pipeline_definition_hash, {column}) "
        "VALUES (%s, '1', %s, %s)"
    )
    expect_violation(conn, CheckViolation, sql, (pipeline_id, HASH, value))


def test_lease_owner_and_expiry_are_a_pair(conn) -> None:
    pipeline_id = make_pipeline(conn)
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash, lease_owner) "
        "VALUES (%s, '1', %s, 'worker-1')",
        (pipeline_id, HASH),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash, lease_expires_at) "
        "VALUES (%s, '1', %s, now() + interval '30 seconds')",
        (pipeline_id, HASH),
    )
    make_run(
        conn,
        pipeline_id,
        lease_owner="worker-1",
        lease_expires_at="2030-01-01T00:00:00+00:00",
    )


def test_client_idempotency_key_unique_when_present_null_allowed(conn) -> None:
    pipeline_id = make_pipeline(conn)
    make_run(conn, pipeline_id)
    make_run(conn, pipeline_id)
    make_run(conn, pipeline_id, client_idempotency_key="same-key")
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash, client_idempotency_key) "
        "VALUES (%s, '1', %s, 'same-key')",
        (pipeline_id, HASH),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_runs (pipeline_id, pipeline_version, pipeline_definition_hash, client_idempotency_key) "
        "VALUES (%s, '1', %s, '   ')",
        (pipeline_id, HASH),
    )


def test_step_uniqueness_and_ordering(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    make_step(conn, run_id, step_key="step_1", step_order=0)
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order) VALUES (%s, 'step_1', 1)",
        (run_id,),
    )
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order) VALUES (%s, 'step_2', 0)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order) VALUES (%s, '  ', 2)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order) VALUES (%s, 'step_neg', -1)",
        (run_id,),
    )


def test_step_attempt_budget_and_fallback_count(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    make_step(
        conn,
        run_id,
        step_key="step_1",
        step_order=0,
        attempt_count=3,
        max_attempts=3,
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order, attempt_count, max_attempts) "
        "VALUES (%s, 'step_2', 1, 4, 3)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order, max_attempts) "
        "VALUES (%s, 'step_3', 2, 0)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order, fallback_count) "
        "VALUES (%s, 'step_4', 3, -1)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_steps (run_id, step_key, step_order, fallback_count) "
        "VALUES (%s, 'step_5', 4, 2)",
        (run_id,),
    )


def test_step_retry_due_index_and_retry_fields(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    make_step(conn, run_id, status="RETRYING", next_retry_at="2030-01-01T00:00:00+00:00")
    index = conn.execute(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
        "AND indexname = 'idx_execution_steps_due_retry'"
    ).fetchone()
    assert index is not None
    assert "WHERE" in index[0] and "next_retry_at" in index[0]


def test_attempt_uniqueness_and_outcome_finished_check(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    step_id = make_step(conn, run_id)
    make_attempt(conn, step_id, action_kind="PRIMARY", attempt_number=1)
    make_attempt(conn, step_id, action_kind="FALLBACK", attempt_number=1)
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO execution_attempts (step_id, action_kind, attempt_number, idempotency_key) "
        "VALUES (%s, 'PRIMARY', 1, 'dup-key')",
        (step_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_attempts (step_id, action_kind, attempt_number, outcome, finished_at, idempotency_key) "
        "VALUES (%s, 'PRIMARY', 2, 'STARTED', now(), 'k')",
        (step_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_attempts (step_id, action_kind, attempt_number, outcome, idempotency_key) "
        "VALUES (%s, 'PRIMARY', 3, 'SUCCEEDED', 'k')",
        (step_id,),
    )
    make_attempt(
        conn,
        step_id,
        action_kind="PRIMARY",
        attempt_number=4,
        outcome="SUCCEEDED",
        finished_at="2030-01-01T00:00:00+00:00",
    )


def test_attempt_idempotency_key_not_blank(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    step_id = make_step(conn, run_id)
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_attempts (step_id, action_kind, attempt_number, idempotency_key) "
        "VALUES (%s, 'PRIMARY', 1, '  ')",
        (step_id,),
    )


def test_checkpoint_constraints_and_text_domains(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    other_run_id = make_run(conn, pipeline_id)
    insert_checkpoint = (
        "INSERT INTO execution_checkpoints "
        "(run_id, step_key, step_order, run_sequence, checkpoint_type, status, attempt_number, "
        "idempotency_key, pipeline_version, pipeline_definition_hash) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, '1', %s)"
    )
    # checkpoint_type/status are deliberately unconstrained non-empty TEXT.
    _insert(
        conn,
        "execution_checkpoints",
        run_id=run_id,
        step_key="step_1",
        step_order=0,
        run_sequence=1,
        checkpoint_type="custom-checkpoint-type",
        status="custom-status",
        attempt_number=1,
        idempotency_key="k1",
        pipeline_version="1",
        pipeline_definition_hash=HASH,
    )
    _insert(
        conn,
        "execution_checkpoints",
        run_id=other_run_id,
        step_key="step_1",
        step_order=0,
        run_sequence=1,
        checkpoint_type="STEP_SUCCESS",
        status="COMMITTED",
        attempt_number=1,
        idempotency_key="k2",
        pipeline_version="1",
        pipeline_definition_hash=HASH,
    )
    expect_violation(
        conn, UniqueViolation, insert_checkpoint,
        (run_id, "step_1", 0, 1, "STEP_SUCCESS", "COMMITTED", 1, "k3", HASH),
    )
    for params in [
        (run_id, "  ", 1, 2, "STEP_SUCCESS", "COMMITTED", 1, "k4", HASH),
        (run_id, "step_1", -1, 2, "STEP_SUCCESS", "COMMITTED", 1, "k8", HASH),
        (run_id, "step_1", 1, 2, "  ", "COMMITTED", 1, "k5", HASH),
        (run_id, "step_1", 1, 2, "STEP_SUCCESS", "  ", 1, "k6", HASH),
        (run_id, "step_1", 1, 2, "STEP_SUCCESS", "COMMITTED", 1, "k7", "not-a-hash"),
    ]:
        expect_violation(conn, CheckViolation, insert_checkpoint, params)


def test_step_success_checkpoint_fields_check_exists(conn) -> None:
    row = conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'public.execution_checkpoints'::regclass "
        "AND conname = 'execution_checkpoints_step_success_fields_check'"
    ).fetchone()
    assert row is not None
    definition = row[0]
    assert "STEP_SUCCESS" in definition
    assert "step_key" in definition
    assert "step_order" in definition


def test_events_actor_and_append_shape(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    _insert(conn, "execution_events", run_id=run_id, event_type="RUN_CREATED", actor="system")
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO execution_events (run_id, event_type, actor) VALUES (%s, 'X', 'robot')",
        (run_id,),
    )


@pytest.mark.parametrize(
    "failure_type",
    [
        "API_TIMEOUT",
        "BAD_TOOL_RESPONSE",
        "CONNECTION_RESET",
        "PROCESS_CRASH_AFTER_CHECKPOINT",
        "PROCESS_CRASH_DURING_STEP",
        "FALLBACK_FAILURE",
        "SIDE_EFFECT_COMMIT_GAP",
    ],
)
def test_v13_supported_fault_types_are_accepted(conn, failure_type) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    _insert(
        conn,
        "fault_plans",
        run_id=run_id,
        step_key="step_1",
        failure_type=failure_type,
    )


@pytest.mark.parametrize(
    "failure_type",
    ["TIMEOUT", "RATE_LIMITED_429", "TOOL_TRANSIENT_ERROR", "HTTP_429", "UNKNOWN"],
)
def test_unlisted_fault_types_are_rejected(conn, failure_type) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO fault_plans (run_id, step_key, failure_type) VALUES (%s, 'step_1', %s)",
        (run_id, failure_type),
    )


def test_fault_plan_remaining_count_and_attempt_checks(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO fault_plans (run_id, step_key, failure_type, remaining_count) "
        "VALUES (%s, 'step_1', 'API_TIMEOUT', -1)",
        (run_id,),
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO fault_plans (run_id, step_key, failure_type, fail_on_attempt) "
        "VALUES (%s, 'step_1', 'API_TIMEOUT', 0)",
        (run_id,),
    )


def test_mock_ledger_idempotency_key_unique(conn) -> None:
    _insert(
        conn,
        "mock_tool_effects",
        idempotency_key="run:step:PRIMARY",
        step_key="step",
        action_kind="PRIMARY",
        result_json={},
    )
    expect_violation(
        conn,
        UniqueViolation,
        "INSERT INTO mock_tool_effects (idempotency_key, step_key, action_kind, result_json) "
        "VALUES ('run:step:PRIMARY', 'step', 'PRIMARY', '{}'::jsonb)",
    )
    # FALLBACK has a distinct key and is therefore a separate ledger entry.
    _insert(
        conn,
        "mock_tool_effects",
        idempotency_key="run:step:FALLBACK",
        step_key="step",
        action_kind="FALLBACK",
        result_json={},
    )
    expect_violation(
        conn,
        CheckViolation,
        "INSERT INTO mock_tool_effects (idempotency_key, step_key, action_kind, result_json) "
        "VALUES ('k', 'step', 'OTHER', '{}'::jsonb)",
    )


def test_delete_is_restricted_across_history(conn) -> None:
    pipeline_id = make_pipeline(conn)
    run_id = make_run(conn, pipeline_id)
    step_id = make_step(conn, run_id)
    make_attempt(conn, step_id)
    expect_violation(
        conn,
        RestrictViolation,
        "DELETE FROM pipeline_definitions WHERE id = %s",
        (pipeline_id,),
    )
    expect_violation(
        conn,
        RestrictViolation,
        "DELETE FROM execution_runs WHERE id = %s",
        (run_id,),
    )
    expect_violation(
        conn,
        RestrictViolation,
        "DELETE FROM execution_steps WHERE id = %s",
        (step_id,),
    )


def test_transaction_rollback_is_atomic(conn) -> None:
    pipeline_id = make_pipeline(conn)
    with pytest.raises(UniqueViolation):
        with conn.transaction():
            _insert(
                conn,
                "execution_runs",
                pipeline_id=pipeline_id,
                pipeline_version="1",
                pipeline_definition_hash=HASH,
            )
            _insert(
                conn,
                "pipeline_definitions",
                name="pipeline",
                version="1",
                definition_hash=HASH,
                definition_json={},
            )
    assert conn.execute("SELECT count(*) FROM execution_runs").fetchone()[0] == 0


def test_expected_indexes_exist(conn) -> None:
    expected = {
        "idx_execution_runs_pipeline",
        "idx_execution_runs_claim_queue",
        "idx_execution_runs_expired_lease",
        "idx_execution_steps_run_status",
        "idx_execution_steps_due_retry",
        "idx_execution_attempts_step",
        "idx_execution_attempts_idempotency_key",
        "idx_execution_checkpoints_run_step",
        "idx_execution_events_run_timeline",
        "idx_fault_plans_pending",
    }
    rows = conn.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
    ).fetchall()
    assert expected <= {row[0] for row in rows}
