"""Healthcheck verdicts, Prometheus exposition, logging, Sentry gating."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from conftest import ACTOR
from voltline.domain import charging, faults
from voltline.health import healthcheck
from voltline.observability import (
    configure_logging,
    error_tracking_enabled,
    get_logger,
    init_error_tracking,
    observability_status,
    render_metrics,
)
from voltline.store import Record, rid
from voltline.timeutil import UTC

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def test_health_ok_on_fresh_database(conn: sqlite3.Connection) -> None:
    report = healthcheck(conn, moment=NOW)
    assert report["status"] == "ok"
    assert report["ok"] is True
    checks = report["checks"]
    assert isinstance(checks, dict)
    assert checks["integrity"] == "ok"
    assert checks["foreign_key_violations"] == 0
    assert checks["schema_version"] == 2
    assert report["warnings"] == []
    entities = report["entities"]
    assert isinstance(entities, dict)
    assert entities["site"] == 0


def test_health_degraded_with_critical_fault(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    faults.open_fault(conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
                      code="FIRE", severity="critical")
    report = healthcheck(conn, moment=NOW)
    assert report["status"] == "degraded"
    assert report["ok"] is False
    warnings = report["warnings"]
    assert isinstance(warnings, list)
    assert "open_critical_faults" in warnings
    assert "faulted_charge_points" in warnings


def test_health_flags_stale_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    charging.start_session(
        conn, actor=ACTOR, connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]), customer_id=rid(network["customer"]),
        start_meter_mwh=0, started_at=NOW - timedelta(hours=30),
    )
    report = healthcheck(conn, moment=NOW)
    checks = report["checks"]
    assert isinstance(checks, dict)
    assert checks["stale_active_sessions"] == 1
    assert report["ok"] is False


def test_metrics_exposition(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    text = render_metrics(conn)
    assert "# TYPE voltline_entity_rows gauge" in text
    assert 'voltline_entity_rows{entity="site"} 1.0' in text
    assert 'voltline_entity_rows{entity="session"} 0.0' in text
    assert "voltline_active_sessions 0.0" in text
    assert "voltline_open_faults 0.0" in text
    assert "voltline_database_bytes" in text
    # Persistent, database-derived: the five seeded records audited.
    assert 'voltline_audit_rows{action="create"} 5.0' in text
    assert "voltline_commands_total" not in text


def test_metrics_reflect_faults_and_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    faults.open_fault(conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
                      code="LED", severity="low")
    text = render_metrics(conn)
    assert "voltline_open_faults 1.0" in text


def test_sentry_disabled_without_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_error_tracking() is False
    assert error_tracking_enabled() is False
    status = observability_status()
    assert "disabled" in str(status["error_tracking"])
    assert "structlog" in str(status["structured_logging"])
    assert "prometheus" in str(status["metrics"])


def test_structured_logging_json(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(json_logs=True)
    get_logger("voltline.test").info("session_started", session_id=7)
    captured = capsys.readouterr()
    assert '"event": "session_started"' in captured.err
    assert '"session_id": 7' in captured.err
    configure_logging(json_logs=False)


