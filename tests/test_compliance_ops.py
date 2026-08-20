"""Compliance: statutory checks and remedial actions."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import compliance_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_compliance_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    check = compliance_ops.record_check(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="legionella",
        result="pass_with_actions",
        checked_on=date(2026, 12, 10),
    )
    assert check["next_due_on"] == "2027-01-09"
    action = compliance_ops.raise_action(
        conn, rid(check), actor=ACTOR, description="Flush outlets", due_on=date(2026, 12, 20)
    )
    compliance_ops.complete_action(conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 18))
    report = compliance_ops.compliance_report(conn, *DECEMBER)
    assert report["pass_permille"] == 1000
    assert report["actions_done_permille"] == 1000


def test_compliance_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    check = cli_json(
        db_path,
        "statutory-check",
        "record",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "fire_alarm",
        "--result",
        "pass",
        "--checked-on",
        "2026-12-10",
    )
    assert check["result"] == "pass"


def test_compliance_trend_empty_estate(conn: sqlite3.Connection) -> None:
    compliance_trend = compliance_ops.compliance_trend(conn, *DECEMBER)
    assert compliance_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert compliance_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert compliance_trend["period_days"] == 31
    assert compliance_trend["check_count_current"] == 0
    assert compliance_trend["check_count_delta"] == 0
    assert compliance_trend["pass_permille_current"] == 0
    assert compliance_trend["pass_permille_delta"] == 0
    assert compliance_trend["action_count_current"] == 0
    assert compliance_trend["action_count_delta"] == 0
    assert compliance_trend["metrics_up"] == 0
    assert compliance_trend["metrics_down"] == 0
    assert compliance_trend["metrics_flat"] == 4


def test_compliance_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as compliance_trend_refusal:
        compliance_ops.compliance_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert compliance_trend_refusal.value.code == "bad_period"


def test_compliance_trend_cli(db_path: Path) -> None:
    compliance_trend_code, compliance_trend_payload, compliance_trend_err = run_json(
        db_path, "statutory-check", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert compliance_trend_code == 0, compliance_trend_err
    assert isinstance(compliance_trend_payload, dict)
    assert compliance_trend_payload["period_days"] == 31
    assert compliance_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert compliance_trend_payload["metrics_flat"] == 4
