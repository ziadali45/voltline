"""Expansion: milestone order, budget control, capacity on completion."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import expansion_ops
from voltline.errors import StateError, ValidationError
from voltline.specs_expansion import MILESTONE_KINDS
from voltline.store import Record, rid

TARGET = date(2027, 12, 1)


def _project(conn: sqlite3.Connection, network: dict[str, Record],
             **kw: object) -> Record:
    return expansion_ops.propose_project(conn, **{
        "actor": ACTOR, "site_id": rid(network["site"]),
        "name": "North yard phase 2", "additional_charge_points": 8,
        "additional_capacity_kw": 600, "budget_cents": 12_000_000,
        "target_on": TARGET,
        "business_case": "Queue data shows 22% of sessions turned away",
        **kw})  # type: ignore[arg-type]


def _approved(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    project = _project(conn, network)
    expansion_ops.approve_project(conn, rid(project), actor=ACTOR,
                                  approved_by="Mina (finance)",
                                  approved_on=date(2027, 3, 1))
    return project


def _all_milestones(conn: sqlite3.Connection, project_id: int) -> dict[str, int]:
    ids: dict[str, int] = {}
    for index, kind in enumerate(MILESTONE_KINDS):
        milestone = expansion_ops.add_milestone(
            conn, project_id, actor=ACTOR, kind=kind,
            due_on=date(2027, 4 + index, 1), owner="Jo Hands")
        ids[kind] = rid(milestone)
    return ids


def test_one_open_project_per_site(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _project(conn, network)
    with pytest.raises(StateError) as second:
        _project(conn, network, name="Phase 3")
    assert second.value.code == "project_already_open"
    with pytest.raises(ValidationError) as empty:
        expansion_ops.propose_project(
            conn, actor=ACTOR, site_id=rid(network["site"]), name="Nothing",
            additional_charge_points=0, additional_capacity_kw=0,
            budget_cents=0, target_on=TARGET, business_case="none")
    assert empty.value.code == "empty_expansion"


def test_budget_lines_capped_by_project_budget(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                  category="hardware",
                                  budgeted_cents=7_000_000)
    with pytest.raises(StateError) as exceed:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                      category="civils",
                                      budgeted_cents=6_000_000)
    assert exceed.value.code == "budget_lines_exceed"
    civils = expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                           category="civils",
                                           budgeted_cents=5_000_000)
    assert civils["budgeted_cents"] == 5_000_000
    approved = expansion_ops.approve_project(
        conn, rid(project), actor=ACTOR, approved_by="Mina (finance)",
        approved_on=date(2027, 3, 1))
    assert approved["status"] == "approved"


def test_commit_then_spend_discipline(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                  category="hardware",
                                  budgeted_cents=7_000_000)
    with pytest.raises(StateError) as uncommitted:
        expansion_ops.record_spend(conn, rid(project), actor=ACTOR,
                                   category="hardware", amount_cents=100_000)
    assert uncommitted.value.code == "spend_exceeds_commitment"
    with pytest.raises(StateError) as overcommit:
        expansion_ops.commit_spend(conn, rid(project), actor=ACTOR,
                                   category="hardware",
                                   amount_cents=7_500_000)
    assert overcommit.value.code == "commitment_exceeds_budget"
    expansion_ops.commit_spend(conn, rid(project), actor=ACTOR,
                               category="hardware", amount_cents=6_500_000)
    line = expansion_ops.record_spend(conn, rid(project), actor=ACTOR,
                                      category="hardware",
                                      amount_cents=6_000_000)
    assert (line["committed_cents"], line["spent_cents"]) == (6_500_000, 6_000_000)
    with pytest.raises(StateError) as shrink:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                      category="hardware",
                                      budgeted_cents=6_000_000)
    assert shrink.value.code == "budget_below_committed"
    with pytest.raises(StateError) as missing:
        expansion_ops.commit_spend(conn, rid(project), actor=ACTOR,
                                   category="fees", amount_cents=1_000)
    assert missing.value.code == "budget_line_missing"


def test_milestones_complete_in_gate_order(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    ids = _all_milestones(conn, rid(project))
    with pytest.raises(StateError) as early:
        expansion_ops.complete_milestone(conn, ids["energisation"],
                                         actor=ACTOR, done_on=date(2027, 5, 1))
    assert early.value.code == "milestone_out_of_order"
    expansion_ops.block_milestone(conn, ids["grid_connection"], actor=ACTOR,
                                  reason="Utility survey delayed")
    summary = expansion_ops.project_summary(conn, rid(project), date(2027, 5, 15))
    assert summary["milestones"][0]["status"] == "blocked"
    assert summary["milestones"][0]["days_overdue"] == 44
    for kind in MILESTONE_KINDS:
        expansion_ops.complete_milestone(conn, ids[kind], actor=ACTOR,
                                         done_on=date(2027, 11, 1))
    summary = expansion_ops.project_summary(conn, rid(project), date(2027, 11, 2))
    assert summary["milestones_done_permille"] == 1000
    assert summary["project"]["status"] == "in_progress"


def test_completion_raises_site_capacity(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    with pytest.raises(StateError) as premature:
        expansion_ops.complete_project(conn, rid(project), actor=ACTOR,
                                       completed_on=date(2027, 12, 1))
    assert premature.value.code == "milestones_outstanding"
    ids = _all_milestones(conn, rid(project))
    for kind in MILESTONE_KINDS:
        expansion_ops.complete_milestone(conn, ids[kind], actor=ACTOR,
                                         done_on=date(2027, 11, 20))
    before = conn.execute("SELECT grid_capacity_kw FROM sites WHERE id = ?",
                          (rid(network["site"]),)).fetchone()["grid_capacity_kw"]
    result = expansion_ops.complete_project(conn, rid(project), actor=ACTOR,
                                            completed_on=date(2027, 12, 1))
    assert result["grid_capacity_kw"] == before + 600
    assert result["capacity_added_kw"] == 600
    assert result["project"]["status"] == "completed"
    successor = _project(conn, network, name="Phase 3")
    assert successor["status"] == "proposed"


