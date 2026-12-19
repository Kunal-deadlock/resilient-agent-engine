from pathlib import Path

import pytest

from engine.config import SettingsError, load_settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_defaults_when_environment_empty():
    settings = load_settings({})
    assert settings.app_env == "development"
    assert settings.log_level == "INFO"
    assert settings.database_url is None
    assert settings.test_database_url is None
    assert settings.run_lease_ttl_seconds == 30
    assert settings.run_heartbeat_interval_secs == 10
    assert settings.recovery_scan_interval_secs == 5
    assert settings.worker_poll_interval_secs == 1
    assert settings.max_attempts_default == 3
    assert settings.base_delay_seconds == 1.0
    assert settings.backoff_multiplier == 2.0
    assert settings.max_delay_seconds == 30.0
    assert settings.fault_injection_enabled is False


def test_valid_overrides_are_applied():
    settings = load_settings(
        {
            "APP_ENV": "test",
            "LOG_LEVEL": "debug",
            "DATABASE_URL": "postgresql://postgres@127.0.0.1:5432/agent_execution_dev",
            "TEST_DATABASE_URL": "postgresql://postgres@127.0.0.1:5432/agent_execution_test",
            "RUN_LEASE_TTL_SECONDS": "60",
            "RUN_HEARTBEAT_INTERVAL_SECS": "20",
            "RECOVERY_SCAN_INTERVAL_SECS": "7",
            "WORKER_POLL_INTERVAL_SECS": "2",
            "MAX_ATTEMPTS_DEFAULT": "5",
            "BASE_DELAY_SECONDS": "0.5",
            "BACKOFF_MULTIPLIER": "3",
            "MAX_DELAY_SECONDS": "45",
            "FAULT_INJECTION_ENABLED": "true",
        }
    )
    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert settings.database_url.endswith("/agent_execution_dev")
    assert settings.test_database_url.endswith("/agent_execution_test")
    assert settings.run_lease_ttl_seconds == 60
    assert settings.run_heartbeat_interval_secs == 20
    assert settings.recovery_scan_interval_secs == 7
    assert settings.worker_poll_interval_secs == 2
    assert settings.max_attempts_default == 5
    assert settings.base_delay_seconds == 0.5
    assert settings.backoff_multiplier == 3.0
    assert settings.max_delay_seconds == 45.0
    assert settings.fault_injection_enabled is True


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APP_ENV", "staging"),
        ("LOG_LEVEL", "TRACE"),
        ("DATABASE_URL", "mysql://localhost/db"),
        ("TEST_DATABASE_URL", "postgresql:///no-host"),
        ("RUN_LEASE_TTL_SECONDS", "0"),
        ("RUN_LEASE_TTL_SECONDS", "abc"),
        ("RUN_HEARTBEAT_INTERVAL_SECS", "0"),
        ("RUN_HEARTBEAT_INTERVAL_SECS", "30"),
        ("RECOVERY_SCAN_INTERVAL_SECS", "-1"),
        ("WORKER_POLL_INTERVAL_SECS", "0"),
        ("MAX_ATTEMPTS_DEFAULT", "0"),
        ("BASE_DELAY_SECONDS", "-1"),
        ("BACKOFF_MULTIPLIER", "0.5"),
        ("MAX_DELAY_SECONDS", "0"),
        ("MAX_DELAY_SECONDS", "0.5"),
        ("FAULT_INJECTION_ENABLED", "yes"),
    ],
)
def test_invalid_values_are_rejected_naming_the_variable(name, value):
    env = {name: value}
    if name == "MAX_DELAY_SECONDS" and value == "0.5":
        env["BASE_DELAY_SECONDS"] = "1"
    with pytest.raises(SettingsError) as excinfo:
        load_settings(env)
    assert name in str(excinfo.value)


def test_fault_injection_rejected_in_production():
    with pytest.raises(SettingsError, match="FAULT_INJECTION_ENABLED"):
        load_settings(
            {"APP_ENV": "production", "FAULT_INJECTION_ENABLED": "true"}
        )


def test_fault_injection_allowed_outside_production():
    assert load_settings({"APP_ENV": "test", "FAULT_INJECTION_ENABLED": "true"}).fault_injection_enabled
    assert load_settings({"APP_ENV": "development", "FAULT_INJECTION_ENABLED": "true"}).fault_injection_enabled


def test_env_example_lists_exactly_the_supported_variables():
    expected = {
        "APP_ENV",
        "LOG_LEVEL",
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "RUN_LEASE_TTL_SECONDS",
        "RUN_HEARTBEAT_INTERVAL_SECS",
        "RECOVERY_SCAN_INTERVAL_SECS",
        "WORKER_POLL_INTERVAL_SECS",
        "MAX_ATTEMPTS_DEFAULT",
        "BASE_DELAY_SECONDS",
        "BACKOFF_MULTIPLIER",
        "MAX_DELAY_SECONDS",
        "FAULT_INJECTION_ENABLED",
    }
    lines = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    keys = {
        line.split("=", 1)[0].strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert keys == expected
    assert "FALLBACK_MAX_ATTEMPTS" not in keys
