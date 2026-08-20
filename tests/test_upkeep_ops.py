"""Upkeep: cadence advances on scheduling, missed visits sweep."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import upkeep_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _plan(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    return upkeep_ops.create_plan(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        contractor="CleanCo",
        frequency_days=7,
        visit_fee_cents=4500,
        starts_on=date(2026, 12, 1),
    )


def test_cadence_scoring_and_issues(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plan = _plan(conn, network)
    with pytest.raises(StateError) as duplicate:
        _plan(conn, network)
    assert duplicate.value.code == "plan_exists"
    first = upkeep_ops.schedule_visit(conn, rid(plan), actor=ACTOR)
    assert first["scheduled_on"] == "2026-12-01"
    second = upkeep_ops.schedule_visit(conn, rid(plan), actor=ACTOR)
    assert second["scheduled_on"] == "2026-12-08"
    completed = upkeep_ops.complete_visit(
        conn, rid(first), actor=ACTOR, completed_on=date(2026, 12, 1), score=92
    )
    assert completed["fee_cents"] == 4500
    issue = upkeep_ops.raise_issue(
        conn, rid(first), actor=ACTOR, description="Bay 2 lighting out", raised_on=date(2026, 12, 1)
    )
    summary = upkeep_ops.plan_summary(conn, rid(plan))
    assert summary["next_due_on"] == "2026-12-15"
    assert summary["mean_score"] == 92
    assert summary["open_issues"] == 1
    upkeep_ops.resolve_issue(
        conn, rid(issue), actor=ACTOR, resolved_on=date(2026, 12, 3), resolution="Lamp replaced"
    )
    swept = upkeep_ops.sweep_missed_visits(conn, actor=ACTOR, today=date(2026, 12, 10))
    assert swept["missed"] == 1
    summary = upkeep_ops.plan_summary(conn, rid(plan))
    assert summary["completion_permille"] == 500
    assert summary["open_issues"] == 0


def test_due_list_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plan = _plan(conn, network)
    upkeep_ops.schedule_visit(conn, rid(plan), actor=ACTOR)
    due = upkeep_ops.visits_due(conn, date(2026, 11, 30), within_days=7)
    assert due["visit_count"] == 1
    report = upkeep_ops.upkeep_report(conn, *DECEMBER)
    assert report["visits"] == 1
    assert report["mean_score"] is None


def test_upkeep_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    plan = cli_json(
        db_path,
        "upkeep-plan",
        "create-plan",
        "--site-id",
        "1",
        "--contractor",
        "CleanCo",
        "--frequency-days",
        "7",
        "--visit-fee-cents",
        "4500",
        "--starts-on",
        "2026-12-01",
    )
    plan_id = str(plan["id"])
    visit = cli_json(db_path, "upkeep-plan", "schedule", plan_id)
    completed = cli_json(
        db_path,
        "upkeep-visit",
        "complete",
        str(visit["id"]),
        "--completed-on",
        "2026-12-01",
        "--score",
        "92",
    )
    assert completed["fee_cents"] == 4500
    summary = cli_json(db_path, "upkeep-plan", "summary", plan_id)
    assert summary["completion_permille"] == 1000


def test_upkeep_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as frequency:
        upkeep_ops.create_plan(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            contractor="CleanCo",
            frequency_days=91,
            visit_fee_cents=1,
            starts_on=date(2026, 12, 1),
        )
    assert frequency.value.code == "bad_frequency"
    with pytest.raises(ValidationError) as fee:
        upkeep_ops.create_plan(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            contractor="CleanCo",
            frequency_days=7,
            visit_fee_cents=-1,
            starts_on=date(2026, 12, 1),
        )
    assert fee.value.code == "bad_visit_fee"
    plan = _plan(conn, network)
    with pytest.raises(ValidationError) as status:
        upkeep_ops.set_plan_status(conn, rid(plan), actor=ACTOR, status="archived")
    assert status.value.code == "bad_plan_status"
    paused = upkeep_ops.set_plan_status(conn, rid(plan), actor=ACTOR, status="paused")
    assert paused["status"] == "paused"
    resumed = upkeep_ops.set_plan_status(conn, rid(plan), actor=ACTOR, status="active")
    assert resumed["status"] == "active"
    visit = upkeep_ops.schedule_visit(conn, rid(plan), actor=ACTOR)
    with pytest.raises(ValidationError) as score:
        upkeep_ops.complete_visit(
            conn, rid(visit), actor=ACTOR, completed_on=date(2026, 12, 1), score=101
        )
    assert score.value.code == "bad_score"
