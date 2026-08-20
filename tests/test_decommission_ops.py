"""Decommissioning: sign-off needs removals and restoration."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import decommission_ops
from voltline.errors import StateError, VoltlineError
from voltline.store import Record, rid


def test_sign_off_gate(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    project = decommission_ops.plan_decommission(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        reason="lease ended",
        starts_on=date(2026, 12, 1),
        budget_cents=500_000,
    )
    removal = decommission_ops.add_removal(
        conn, rid(project), actor=ACTOR, asset_label="charger 1", disposal="reuse"
    )
    decommission_ops.record_restoration(
        conn,
        rid(project),
        actor=ACTOR,
        works="resurfaced bays",
        cost_cents=120_000,
        completed_on=date(2026, 12, 15),
        inspector="Surveyor",
    )
    with pytest.raises(StateError) as pending:
        decommission_ops.sign_off(conn, rid(project), actor=ACTOR, signed_off_on=date(2026, 12, 16))
    assert pending.value.code == "removals_pending"
    decommission_ops.complete_removal(
        conn, rid(removal), actor=ACTOR, removed_on=date(2026, 12, 16), proceeds_cents=30_000
    )
    signed = decommission_ops.sign_off(
        conn, rid(project), actor=ACTOR, signed_off_on=date(2026, 12, 17)
    )
    assert signed["status"] == "signed_off"
    assert signed["spent_cents"] == 120_000
    assert (
        refusal_code(
            lambda: decommission_ops.sign_off(
                conn, rid(project), actor=ACTOR, signed_off_on=date(2026, 12, 18)
            )
        )
        == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: decommission_ops.plan_decommission(
                conn,
                actor=ACTOR,
                site_id=rid(network["site"]),
                reason="again",
                starts_on=date(2026, 12, 20),
                budget_cents=-1,
            )
        )
        == "bad_budget"
    )
    report = decommission_ops.decommission_report(conn, *DECEMBER)
    assert report["project_count"] == 1
    assert report["proceeds_cents"] == 30_000


def test_decommission_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    project = cli_json(
        db_path,
        "decommission-project",
        "plan",
        "--site-id",
        str(cli_network["site"]),
        "--reason",
        "lease ended",
        "--starts-on",
        "2026-12-01",
    )
    assert project["status"] == "planned"


def test_decommission_trend_empty_estate(conn: sqlite3.Connection) -> None:
    decommission_trend = decommission_ops.decommission_trend(conn, *DECEMBER)
    assert decommission_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert decommission_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert decommission_trend["period_days"] == 31
    assert decommission_trend["project_count_current"] == 0
    assert decommission_trend["project_count_delta"] == 0
    assert decommission_trend["spent_cents_current"] == 0
    assert decommission_trend["spent_cents_delta"] == 0
    assert decommission_trend["proceeds_cents_current"] == 0
    assert decommission_trend["proceeds_cents_delta"] == 0
    assert decommission_trend["metrics_up"] == 0
    assert decommission_trend["metrics_down"] == 0
    assert decommission_trend["metrics_flat"] == 3


def test_decommission_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as decommission_trend_refusal:
        decommission_ops.decommission_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert decommission_trend_refusal.value.code == "bad_period"


def test_decommission_trend_cli(db_path: Path) -> None:
    decommission_trend_code, decommission_trend_payload, decommission_trend_err = run_json(
        db_path, "decommission-project", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert decommission_trend_code == 0, decommission_trend_err
    assert isinstance(decommission_trend_payload, dict)
    assert decommission_trend_payload["period_days"] == 31
    assert decommission_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert decommission_trend_payload["metrics_flat"] == 3
