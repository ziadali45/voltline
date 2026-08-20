"""Energy audits: measures and payback."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import energyaudit_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_audit_payback(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = energyaudit_ops.schedule_audit(
        conn, actor=ACTOR, site_id=rid(network["site"]), auditor="Ana", audit_on=date(2026, 12, 10)
    )
    energyaudit_ops.complete_audit(conn, rid(audit), actor=ACTOR, baseline_kwh=50_000)
    measure = energyaudit_ops.propose_measure(
        conn,
        rid(audit),
        actor=ACTOR,
        measure="LED lighting",
        cost_cents=120_000,
        annual_saving_cents=60_000,
    )
    energyaudit_ops.implement_measure(conn, rid(measure), actor=ACTOR)
    report = energyaudit_ops.energyaudit_report(conn, *DECEMBER)
    assert report["payback_months"] == 24
    assert report["implemented_saving_cents"] == 60_000


def test_energyaudit_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    audit = cli_json(
        db_path,
        "energy-audit",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--auditor",
        "Ana",
        "--audit-on",
        "2026-12-10",
    )
    assert audit["status"] == "scheduled"


def test_energyaudit_trend_empty_estate(conn: sqlite3.Connection) -> None:
    energyaudit_trend = energyaudit_ops.energyaudit_trend(conn, *DECEMBER)
    assert energyaudit_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert energyaudit_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert energyaudit_trend["period_days"] == 31
    assert energyaudit_trend["audit_count_current"] == 0
    assert energyaudit_trend["audit_count_delta"] == 0
    assert energyaudit_trend["measure_count_current"] == 0
    assert energyaudit_trend["measure_count_delta"] == 0
    assert energyaudit_trend["implemented_saving_cents_current"] == 0
    assert energyaudit_trend["implemented_saving_cents_delta"] == 0
    assert energyaudit_trend["metrics_up"] == 0
    assert energyaudit_trend["metrics_down"] == 0
    assert energyaudit_trend["metrics_flat"] == 4


def test_energyaudit_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as energyaudit_trend_refusal:
        energyaudit_ops.energyaudit_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert energyaudit_trend_refusal.value.code == "bad_period"


def test_energyaudit_trend_cli(db_path: Path) -> None:
    energyaudit_trend_code, energyaudit_trend_payload, energyaudit_trend_err = run_json(
        db_path, "energy-audit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert energyaudit_trend_code == 0, energyaudit_trend_err
    assert isinstance(energyaudit_trend_payload, dict)
    assert energyaudit_trend_payload["period_days"] == 31
    assert energyaudit_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert energyaudit_trend_payload["metrics_flat"] == 4
