"""HVAC: faults cleared by repair visits."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_register
from voltline.domain import hvac_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_hvac_fault_repair(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = hvac_ops.register_unit(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Boiler 1",
        kind="boiler",
        capacity_kw=200,
        installed_on=date(2024, 1, 10),
    )
    hvac_ops.report_fault(conn, rid(unit), actor=ACTOR)
    visit = hvac_ops.schedule_visit(
        conn, rid(unit), actor=ACTOR, kind="repair", visit_on=date(2026, 12, 10)
    )
    hvac_ops.complete_visit(conn, rid(visit), actor=ACTOR, engineer="Ana")
    report = hvac_ops.hvac_report(conn, *DECEMBER)
    assert report["running_permille"] == 1000
    assert report["capacity_kw"] == 200


def test_hvac_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    unit = site_register(
        db_path,
        cli_network,
        "hvac-unit",
        "--label",
        "Chiller 1",
        "--kind",
        "chiller",
        "--capacity-kw",
        "150",
    )
    assert unit["status"] == "running"
    assert unit["capacity_kw"] == 150
    assert unit["installed_on"] == "2024-01-10"


def test_hvac_trend_empty_estate(conn: sqlite3.Connection) -> None:
    hvac_trend = hvac_ops.hvac_trend(conn, *DECEMBER)
    assert hvac_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert hvac_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert hvac_trend["period_days"] == 31
    assert hvac_trend["unit_count_current"] == 0
    assert hvac_trend["unit_count_delta"] == 0
    assert hvac_trend["running_permille_current"] == 0
    assert hvac_trend["running_permille_delta"] == 0
    assert hvac_trend["visit_count_current"] == 0
    assert hvac_trend["visit_count_delta"] == 0
    assert hvac_trend["metrics_up"] == 0
    assert hvac_trend["metrics_down"] == 0
    assert hvac_trend["metrics_flat"] == 4


def test_hvac_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as hvac_trend_refusal:
        hvac_ops.hvac_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert hvac_trend_refusal.value.code == "bad_period"


def test_hvac_trend_cli(db_path: Path) -> None:
    hvac_trend_code, hvac_trend_payload, hvac_trend_err = run_json(
        db_path, "hvac-unit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert hvac_trend_code == 0, hvac_trend_err
    assert isinstance(hvac_trend_payload, dict)
    assert hvac_trend_payload["period_days"] == 31
    assert hvac_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert hvac_trend_payload["metrics_flat"] == 4
