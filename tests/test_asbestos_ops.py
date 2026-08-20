"""Asbestos: register risk and surveys."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_cli
from voltline.domain import asbestos_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_asbestos_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    entry = asbestos_ops.register_entry(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Boiler room",
        material="Pipe lagging",
        risk="high",
        identified_on=date(2026, 12, 10),
    )
    assert entry["reinspect_on"] == "2027-03-10"
    asbestos_ops.record_survey(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="management",
        surveyor="Ana",
        surveyed_on=date(2026, 12, 10),
        samples=5,
    )
    report = asbestos_ops.asbestos_report(conn, *DECEMBER)
    assert report["high_risk_permille"] == 1000
    assert report["samples"] == 5


def test_asbestos_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    entry = site_cli(
        db_path,
        cli_network,
        "asbestos-entry",
        "register",
        "--location",
        "Roof",
        "--material",
        "Tiles",
        "--risk",
        "low",
        "--identified-on",
        "2026-12-10",
    )
    assert entry["status"] == "present"
    assert entry["location"] == "Roof"
    assert entry["risk"] == "low"


def test_asbestos_trend_empty_estate(conn: sqlite3.Connection) -> None:
    asbestos_trend = asbestos_ops.asbestos_trend(conn, *DECEMBER)
    assert asbestos_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert asbestos_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert asbestos_trend["period_days"] == 31
    assert asbestos_trend["entry_count_current"] == 0
    assert asbestos_trend["entry_count_delta"] == 0
    assert asbestos_trend["high_risk_permille_current"] == 0
    assert asbestos_trend["high_risk_permille_delta"] == 0
    assert asbestos_trend["survey_count_current"] == 0
    assert asbestos_trend["survey_count_delta"] == 0
    assert asbestos_trend["metrics_up"] == 0
    assert asbestos_trend["metrics_down"] == 0
    assert asbestos_trend["metrics_flat"] == 4


def test_asbestos_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as asbestos_trend_refusal:
        asbestos_ops.asbestos_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert asbestos_trend_refusal.value.code == "bad_period"


def test_asbestos_trend_cli(db_path: Path) -> None:
    asbestos_trend_code, asbestos_trend_payload, asbestos_trend_err = run_json(
        db_path, "asbestos-entry", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert asbestos_trend_code == 0, asbestos_trend_err
    assert isinstance(asbestos_trend_payload, dict)
    assert asbestos_trend_payload["period_days"] == 31
    assert asbestos_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert asbestos_trend_payload["metrics_flat"] == 4
