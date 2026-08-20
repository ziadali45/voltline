"""Apprentices: placements, modules and qualification."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import apprentice_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_qualification(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    apprentice = apprentice_ops.enrol_apprentice(
        conn, actor=ACTOR, name="Ana", cohort="2026", started_on=date(2026, 12, 1)
    )
    apprentice_ops.start_placement(
        conn,
        actor=ACTOR,
        apprentice_id=rid(apprentice),
        site_id=rid(network["site"]),
        starts_on=date(2026, 12, 5),
        ends_on=date(2027, 3, 5),
    )
    for index in range(6):
        apprentice_ops.assess_module(
            conn,
            actor=ACTOR,
            apprentice_id=rid(apprentice),
            module=f"module-{index}",
            result="pass",
            score=80,
            assessed_on=date(2026, 12, 10),
        )
    report = apprentice_ops.apprentice_report(conn, *DECEMBER)
    assert report["qualified_count"] == 1
    assert report["pass_permille"] == 1000


def test_apprentice_cli(db_path: Path) -> None:
    apprentice = cli_json(
        db_path,
        "apprentice",
        "enrol",
        "--name",
        "Ana",
        "--cohort",
        "2026",
        "--started-on",
        "2026-12-01",
    )
    assert apprentice["status"] == "enrolled"


def test_apprentice_trend_empty_estate(conn: sqlite3.Connection) -> None:
    apprentice_trend = apprentice_ops.apprentice_trend(conn, *DECEMBER)
    assert apprentice_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert apprentice_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert apprentice_trend["period_days"] == 31
    assert apprentice_trend["apprentice_count_current"] == 0
    assert apprentice_trend["apprentice_count_delta"] == 0
    assert apprentice_trend["qualified_count_current"] == 0
    assert apprentice_trend["qualified_count_delta"] == 0
    assert apprentice_trend["module_count_current"] == 0
    assert apprentice_trend["module_count_delta"] == 0
    assert apprentice_trend["metrics_up"] == 0
    assert apprentice_trend["metrics_down"] == 0
    assert apprentice_trend["metrics_flat"] == 5


def test_apprentice_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as apprentice_trend_refusal:
        apprentice_ops.apprentice_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert apprentice_trend_refusal.value.code == "bad_period"


def test_apprentice_trend_cli(db_path: Path) -> None:
    apprentice_trend_code, apprentice_trend_payload, apprentice_trend_err = run_json(
        db_path, "apprentice", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert apprentice_trend_code == 0, apprentice_trend_err
    assert isinstance(apprentice_trend_payload, dict)
    assert apprentice_trend_payload["period_days"] == 31
    assert apprentice_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert apprentice_trend_payload["metrics_flat"] == 5
