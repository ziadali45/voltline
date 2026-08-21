"""Expansion: milestone order, budget control, capacity on completion."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import expansion_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.specs_expansion import MILESTONE_KINDS
from voltline.store import Record, rid

TARGET = date(2027, 12, 1)


def _project(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return expansion_ops.propose_project(conn, **{
        "actor": ACTOR, "site_id": rid(network["site"]),
        "name": "North yard phase 2", "additional_charge_points": 8,
        "additional_capacity_kw": 600, "budget_cents": 12_000_000,
        "target_on": TARGET,
        "business_case": "Queue data shows 22% of sessions turned away",
        **kw})  # type: ignore[arg-type]


def _approved(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    project = _project(conn, network)
    expansion_ops.approve_project(conn, rid(project), actor=ACTOR, approved_by="Mina (finance)",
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
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR, category="hardware",
                                  budgeted_cents=7_000_000)
    with pytest.raises(StateError) as exceed:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR, category="civils",
                                      budgeted_cents=6_000_000)
    assert exceed.value.code == "budget_lines_exceed"
    civils = expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                           category="civils", budgeted_cents=5_000_000)
    assert civils["budgeted_cents"] == 5_000_000
    approved = expansion_ops.approve_project(
        conn, rid(project), actor=ACTOR, approved_by="Mina (finance)",
        approved_on=date(2027, 3, 1))
    assert approved["status"] == "approved"


def test_commit_then_spend_discipline(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR, category="hardware",
                                  budgeted_cents=7_000_000)
    with pytest.raises(StateError) as uncommitted:
        expansion_ops.record_spend(conn, rid(project), actor=ACTOR,
                                   category="hardware", amount_cents=100_000)
    assert uncommitted.value.code == "spend_exceeds_commitment"
    with pytest.raises(StateError) as overcommit:
        expansion_ops.commit_spend(conn, rid(project), actor=ACTOR, category="hardware",
                                   amount_cents=7_500_000)
    assert overcommit.value.code == "commitment_exceeds_budget"
    expansion_ops.commit_spend(conn, rid(project), actor=ACTOR,
                               category="hardware", amount_cents=6_500_000)
    line = expansion_ops.record_spend(conn, rid(project), actor=ACTOR,
                                      category="hardware", amount_cents=6_000_000)
    assert (line["committed_cents"], line["spent_cents"]) == (6_500_000, 6_000_000)
    with pytest.raises(StateError) as shrink:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR, category="hardware",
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
        expansion_ops.complete_milestone(conn, ids[kind], actor=ACTOR, done_on=date(2027, 11, 1))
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
        expansion_ops.complete_milestone(conn, ids[kind], actor=ACTOR, done_on=date(2027, 11, 20))
    before = conn.execute("SELECT grid_capacity_kw FROM sites WHERE id = ?",
                          (rid(network["site"]),)).fetchone()["grid_capacity_kw"]
    result = expansion_ops.complete_project(conn, rid(project), actor=ACTOR,
                                            completed_on=date(2027, 12, 1))
    assert result["grid_capacity_kw"] == before + 600
    assert result["capacity_added_kw"] == 600
    assert result["project"]["status"] == "completed"
    successor = _project(conn, network, name="Phase 3")
    assert successor["status"] == "proposed"


def test_cancel_refuses_after_spend(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                  category="fees", budgeted_cents=100_000)
    expansion_ops.commit_spend(conn, rid(project), actor=ACTOR,
                               category="fees", amount_cents=50_000)
    expansion_ops.record_spend(conn, rid(project), actor=ACTOR,
                               category="fees", amount_cents=50_000)
    with pytest.raises(StateError) as spent:
        expansion_ops.cancel_project(conn, rid(project), actor=ACTOR, reason="Demand moved")
    assert spent.value.code == "project_has_spend"


def test_expansion_report_pipeline(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _approved(conn, network)
    ids = _all_milestones(conn, rid(project))
    expansion_ops.block_milestone(conn, ids["civils"], actor=ACTOR,
                                  reason="Ground contamination survey")
    report = expansion_ops.expansion_report(
        conn, date(2027, 1, 1), date(2027, 12, 31))
    assert report["projects"] == 1
    assert report["by_status"] == {"approved": 1}
    assert report["capacity_planned_kw"] == 600
    assert report["charge_points_planned"] == 8
    assert report["cost_per_kw_cents"] == 20_000
    assert report["blocked_milestones"] == 1


def test_expansion_cli_round_trip(db_path: Path) -> None:
    site = cli_json(db_path, "site", "create", "--name", "Expand Yard",
                    "--code", "EXPAND", "--grid-capacity-kw", "400",
                    "--status", "active")
    project = cli_json(
        db_path, "expansion-project", "propose", "--site-id", str(site["id"]),
        "--name", "Phase 2", "--additional-charge-points", "4",
        "--additional-capacity-kw", "300", "--budget-cents", "6000000",
        "--target-on", "2027-12-01",
        "--business-case", "Queues at peak exceed 20 minutes")
    cli_json(db_path, "expansion-project", "approve", str(project["id"]),
             "--approved-by", "Mina (finance)", "--approved-on", "2027-03-01")
    milestone = cli_json(db_path, "expansion-project", "add-milestone",
                         str(project["id"]), "--kind", "grid_connection",
                         "--due-on", "2027-05-01", "--owner", "Jo Hands")
    done = cli_json(db_path, "expansion-milestone", "complete",
                    str(milestone["id"]), "--done-on", "2027-04-28")
    assert done["status"] == "done"
    summary = cli_json(db_path, "expansion-project", "summary",
                       str(project["id"]), "--today", "2027-05-02")
    assert summary["milestones_done_permille"] == 1000
    assert summary["budget"]["unallocated_cents"] == 6_000_000


def test_expansion_input_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    with pytest.raises(ValidationError) as budget:
        _project(conn, network, budget_cents=-1)
    assert budget.value.code == "bad_budget"
    project = _project(conn, network)
    with pytest.raises(StateError) as milestone_early:
        expansion_ops.add_milestone(conn, rid(project), actor=ACTOR,
                                    kind="civils", due_on=date(2027, 5, 1),
                                    owner="Jo Hands")
    assert milestone_early.value.code == "project_not_approved"
    expansion_ops.approve_project(conn, rid(project), actor=ACTOR, approved_by="Mina (finance)",
                                  approved_on=date(2027, 3, 1))
    with pytest.raises(StateError) as reapprove:
        expansion_ops.approve_project(conn, rid(project), actor=ACTOR, approved_by="Mina (finance)",
                                      approved_on=date(2027, 3, 2))
    assert reapprove.value.code == "project_not_proposed"
    with pytest.raises(ValidationError) as kind:
        expansion_ops.add_milestone(conn, rid(project), actor=ACTOR, kind="landscaping",
                                    due_on=date(2027, 5, 1), owner="Jo Hands")
    assert kind.value.code == "bad_milestone_kind"
    civils = expansion_ops.add_milestone(conn, rid(project), actor=ACTOR,
                                         kind="civils",
                                         due_on=date(2027, 5, 1),
                                         owner="Jo Hands")
    with pytest.raises(StateError) as duplicate:
        expansion_ops.add_milestone(conn, rid(project), actor=ACTOR,
                                    kind="civils", due_on=date(2027, 6, 1),
                                    owner="Jo Hands")
    assert duplicate.value.code == "milestone_exists"
    with pytest.raises(ValidationError) as category:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR, category="marketing",
                                      budgeted_cents=1_000)
    assert category.value.code == "bad_budget_category"
    with pytest.raises(ValidationError) as negative:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                      category="fees", budgeted_cents=-5)
    assert negative.value.code == "bad_budget"
    expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                  category="fees", budgeted_cents=100_000)
    raised = expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                           category="fees",
                                           budgeted_cents=150_000)
    assert raised["budgeted_cents"] == 150_000
    with pytest.raises(ValidationError) as commit_zero:
        expansion_ops.commit_spend(conn, rid(project), actor=ACTOR, category="fees", amount_cents=0)
    assert commit_zero.value.code == "bad_amount"
    with pytest.raises(ValidationError) as spend_zero:
        expansion_ops.record_spend(conn, rid(project), actor=ACTOR, category="fees", amount_cents=0)
    assert spend_zero.value.code == "bad_amount"
    expansion_ops.complete_milestone(conn, rid(civils), actor=ACTOR, done_on=date(2027, 4, 20))
    with pytest.raises(StateError) as recomplete:
        expansion_ops.complete_milestone(conn, rid(civils), actor=ACTOR, done_on=date(2027, 4, 21))
    assert recomplete.value.code == "milestone_not_open"
    with pytest.raises(StateError) as block_done:
        expansion_ops.block_milestone(conn, rid(civils), actor=ACTOR,
                                      reason="too late")
    assert block_done.value.code == "milestone_not_open"
    cancelled_project = expansion_ops.cancel_project(conn, rid(project), actor=ACTOR,
                                             reason="Grid offer withdrawn")
    assert cancelled_project["status"] == "cancelled"
    with pytest.raises(StateError) as closed:
        expansion_ops.set_budget_line(conn, rid(project), actor=ACTOR,
                                      category="fees", budgeted_cents=1_000)
    assert closed.value.code == "project_closed"
    with pytest.raises(StateError) as recancel:
        expansion_ops.cancel_project(conn, rid(project), actor=ACTOR, reason="again")
    assert recancel.value.code == "project_closed"


def test_expansion_trend_empty_estate(conn: sqlite3.Connection) -> None:
    expansion_trend = expansion_ops.expansion_trend(conn, *DECEMBER)
    assert expansion_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert expansion_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert expansion_trend["period_days"] == 31
    assert expansion_trend["projects_current"] == 0
    assert expansion_trend["projects_delta"] == 0
    assert expansion_trend["capacity_planned_kw_current"] == 0
    assert expansion_trend["capacity_planned_kw_delta"] == 0
    assert expansion_trend["charge_points_planned_current"] == 0
    assert expansion_trend["charge_points_planned_delta"] == 0
    assert expansion_trend["metrics_up"] == 0
    assert expansion_trend["metrics_down"] == 0
    assert expansion_trend["metrics_flat"] == 5


def test_expansion_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as expansion_trend_refusal:
        expansion_ops.expansion_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert expansion_trend_refusal.value.code == "bad_period"


def test_expansion_trend_cli(db_path: Path) -> None:
    expansion_trend_code, expansion_trend_payload, expansion_trend_err = run_json(
        db_path, "expansion-project", "trend", "--from", "2026-12-01", "--to", "2026-12-31")
    assert expansion_trend_code == 0, expansion_trend_err
    assert isinstance(expansion_trend_payload, dict)
    assert expansion_trend_payload["period_days"] == 31
    assert expansion_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert expansion_trend_payload["metrics_flat"] == 5
