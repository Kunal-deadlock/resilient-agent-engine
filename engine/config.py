"""Environment-based configuration for the Tier 1 engine.

All settings are read from the process environment. Real ``.env`` files are
never read implicitly and must never be committed; ``.env.example`` documents
the supported variables.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

APP_ENVS = ("development", "test", "production")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class SettingsError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str | None = None
    test_database_url: str | None = None
    run_lease_ttl_seconds: int = 30
    run_heartbeat_interval_secs: int = 10
    recovery_scan_interval_secs: int = 5
    worker_poll_interval_secs: int = 1
    max_attempts_default: int = 3
    base_delay_seconds: float = 1.0
    backoff_multiplier: float = 2.0
    max_delay_seconds: float = 30.0
    fault_injection_enabled: bool = False


def _raw(environ: Mapping[str, str], name: str) -> str | None:
    value = environ.get(name)
    if value is None:
        return None
    value = value.strip()
    return value if value != "" else None


def _parse_int(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = _raw(environ, name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be an integer, got {raw!r}") from exc


def _parse_float(environ: Mapping[str, str], name: str, default: float) -> float:
    raw = _raw(environ, name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be a number, got {raw!r}") from exc


def _parse_bool(environ: Mapping[str, str], name: str, default: bool) -> bool:
    raw = _raw(environ, name)
    if raw is None:
        return default
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    raise SettingsError(f"{name} must be 'true' or 'false', got {raw!r}")


def _parse_url(environ: Mapping[str, str], name: str) -> str | None:
    raw = _raw(environ, name)
    if raw is None:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in ("postgresql", "postgres") or not parts.hostname:
        raise SettingsError(
            f"{name} must be a postgresql:// URL with a host, got {raw!r}"
        )
    return raw


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Load and validate settings from ``environ`` (defaults to os.environ)."""
    env = os.environ if environ is None else environ

    app_env = (_raw(env, "APP_ENV") or "development").lower()
    if app_env not in APP_ENVS:
        raise SettingsError(
            f"APP_ENV must be one of {', '.join(APP_ENVS)}, got {app_env!r}"
        )

    log_level = (_raw(env, "LOG_LEVEL") or "INFO").upper()
    if log_level not in LOG_LEVELS:
        raise SettingsError(
            f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}, got {log_level!r}"
        )

    database_url = _parse_url(env, "DATABASE_URL")
    test_database_url = _parse_url(env, "TEST_DATABASE_URL")

    lease_ttl = _parse_int(env, "RUN_LEASE_TTL_SECONDS", 30)
    if lease_ttl <= 0:
        raise SettingsError("RUN_LEASE_TTL_SECONDS must be > 0")

    heartbeat = _parse_int(env, "RUN_HEARTBEAT_INTERVAL_SECS", 10)
    if heartbeat <= 0:
        raise SettingsError("RUN_HEARTBEAT_INTERVAL_SECS must be > 0")
    if heartbeat >= lease_ttl:
        raise SettingsError(
            "RUN_HEARTBEAT_INTERVAL_SECS must be less than RUN_LEASE_TTL_SECONDS"
        )

    scan_interval = _parse_int(env, "RECOVERY_SCAN_INTERVAL_SECS", 5)
    if scan_interval <= 0:
        raise SettingsError("RECOVERY_SCAN_INTERVAL_SECS must be > 0")

    poll_interval = _parse_int(env, "WORKER_POLL_INTERVAL_SECS", 1)
    if poll_interval <= 0:
        raise SettingsError("WORKER_POLL_INTERVAL_SECS must be > 0")

    max_attempts = _parse_int(env, "MAX_ATTEMPTS_DEFAULT", 3)
    if max_attempts < 1:
        raise SettingsError("MAX_ATTEMPTS_DEFAULT must be >= 1")

    base_delay = _parse_float(env, "BASE_DELAY_SECONDS", 1.0)
    if base_delay < 0:
        raise SettingsError("BASE_DELAY_SECONDS must be >= 0")

    multiplier = _parse_float(env, "BACKOFF_MULTIPLIER", 2.0)
    if multiplier < 1:
        raise SettingsError("BACKOFF_MULTIPLIER must be >= 1")

    max_delay = _parse_float(env, "MAX_DELAY_SECONDS", 30.0)
    if max_delay <= 0:
        raise SettingsError("MAX_DELAY_SECONDS must be > 0")
    if max_delay < base_delay:
        raise SettingsError("MAX_DELAY_SECONDS must be >= BASE_DELAY_SECONDS")

    fault_injection = _parse_bool(env, "FAULT_INJECTION_ENABLED", False)
    if fault_injection and app_env == "production":
        raise SettingsError(
            "FAULT_INJECTION_ENABLED cannot be true when APP_ENV=production"
        )

    return Settings(
        app_env=app_env,
        log_level=log_level,
        database_url=database_url,
        test_database_url=test_database_url,
        run_lease_ttl_seconds=lease_ttl,
        run_heartbeat_interval_secs=heartbeat,
        recovery_scan_interval_secs=scan_interval,
        worker_poll_interval_secs=poll_interval,
        max_attempts_default=max_attempts,
        base_delay_seconds=base_delay,
        backoff_multiplier=multiplier,
        max_delay_seconds=max_delay,
        fault_injection_enabled=fault_injection,
    )
