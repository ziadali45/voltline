"""Safety: notification clocks, investigation, verified closure."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import safety_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

OCCURRED = datetime(2027, 3, 10, 14, 0, tzinfo=UTC)


def _report(conn: sqlite3.Connection, network: dict[str, Record],
            **kw: object) -> Record:
    return safety_ops.report_incident(conn, **{
        "actor": ACTOR, "site_id": rid(network["site"]),
        "kind": "arc_flash", "severity": "major",
        "occurred_at": OCCURRED,
        "description": "Arc flash while resetting cabinet breaker",
        "reported_by": "Sam Field",
        "immediate_action": "Cabinet isolated and locked out",
        "at": OCCURRED + timedelta(hours=1), **kw})  # type: ignore[arg-type]


def _investigated(conn: sqlite3.Connection,
                  network: dict[str, Record]) -> Record:
    incident = _report(conn, network)["incident"]
    safety_ops.notify_regulator(conn, rid(incident), actor=ACTOR,
                                at=OCCURRED + timedelta(hours=20))
    safety_ops.start_investigation(conn, rid(incident), actor=ACTOR,
                                   investigator="Priya Nair")
    safety_ops.record_root_cause(
        conn, rid(incident), actor=ACTOR,
        root_cause="Breaker reset procedure skipped the discharge wait")
    return incident


def test_major_incident_sets_notification_clock(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    result = _report(conn, network)
    assert result["notification_required"] is True
    assert result["notify_by"] == "2027-03-13T14:00:00Z"
    minor = _report(conn, network, kind="near_miss", severity="minor",
                    immediate_action=None,
                    description="Cable trip hazard spotted on walkway")
    assert minor["notification_required"] is False
    assert minor["notify_by"] is None
    with pytest.raises(ValidationError) as bare:
        _report(conn, network, severity="critical", immediate_action=None)
    assert bare.value.code == "missing_immediate_action"
    with pytest.raises(ValidationError) as future:
        _report(conn, network, occurred_at=OCCURRED + timedelta(days=2))
    assert future.value.code == "incident_in_future"


def test_notification_lateness_measured(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    incident = _report(conn, network)["incident"]
    late = safety_ops.notify_regulator(
        conn, rid(incident), actor=ACTOR, at=OCCURRED + timedelta(hours=80))
    assert late["on_time"] is False
    assert late["hours_late"] == 8
    with pytest.raises(StateError) as again:
        safety_ops.notify_regulator(conn, rid(incident), actor=ACTOR,
                                    at=OCCURRED + timedelta(hours=81))
    assert again.value.code == "already_notified"
    minor = _report(conn, network, kind="slip_trip", severity="minor",
                    immediate_action=None,
                    description="Slip on wet paint, no injury")["incident"]
    with pytest.raises(StateError) as needless:
        safety_ops.notify_regulator(conn, rid(minor), actor=ACTOR, at=OCCURRED)
    assert needless.value.code == "notification_not_required"


def test_investigation_separation_for_major(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    incident = _report(conn, network)["incident"]
    with pytest.raises(StateError) as conflict:
        safety_ops.start_investigation(conn, rid(incident), actor=ACTOR,
                                       investigator="Sam Field")
    assert conflict.value.code == "investigator_conflict"
    investigating = safety_ops.start_investigation(
        conn, rid(incident), actor=ACTOR, investigator="Priya Nair")
    assert investigating["status"] == "investigating"
    with pytest.raises(StateError) as premature_close:
        safety_ops.close_incident(conn, rid(incident), actor=ACTOR,
                                  closed_on=date(2027, 3, 20))
    assert premature_close.value.code == "incident_not_closable"


def test_actions_gate_closure_and_self_verification(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    incident = _investigated(conn, network)
    with pytest.raises(StateError) as no_actions:
        safety_ops.close_incident(conn, rid(incident), actor=ACTOR,
                                  closed_on=date(2027, 4, 1))
    assert no_actions.value.code == "no_corrective_actions"
    retrain = safety_ops.add_action(
        conn, rid(incident), actor=ACTOR,
        action="Retrain all technicians on discharge wait",
        owner="Jo Hands", due_on=date(2027, 4, 15))
    signage = safety_ops.add_action(
        conn, rid(incident), actor=ACTOR,
        action="Fit discharge warning placards to cabinets",
        owner="Sam Field", due_on=date(2027, 4, 1))
    with pytest.raises(StateError) as unverified:
        safety_ops.close_incident(conn, rid(incident), actor=ACTOR,
                                  closed_on=date(2027, 4, 2))
    assert unverified.value.code == "actions_unverified"
    safety_ops.complete_action(conn, rid(retrain), actor=ACTOR,
                               done_on=date(2027, 4, 10),
                               evidence="Training register signed by 14 staff")
    with pytest.raises(StateError) as selfish:
        safety_ops.verify_action(conn, rid(retrain), actor=ACTOR,
                                 verified_by="Jo Hands",
                                 verified_on=date(2027, 4, 11))
    assert selfish.value.code == "self_verification"
    safety_ops.verify_action(conn, rid(retrain), actor=ACTOR,
                             verified_by="Priya Nair",
                             verified_on=date(2027, 4, 11))
    safety_ops.complete_action(conn, rid(signage), actor=ACTOR,
                               done_on=date(2027, 3, 30),
                               evidence="Photos of placards on 6 cabinets")
    safety_ops.verify_action(conn, rid(signage), actor=ACTOR,
                             verified_by="Priya Nair",
                             verified_on=date(2027, 3, 31))
    closed = safety_ops.close_incident(conn, rid(incident), actor=ACTOR,
                                       closed_on=date(2027, 4, 12))
    assert closed["status"] == "closed"


def test_overdue_sweep_and_summary_ages(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    incident = _investigated(conn, network)
    safety_ops.add_action(conn, rid(incident), actor=ACTOR,
                          action="Replace cabinet interlock",
                          owner="Jo Hands", due_on=date(2027, 3, 25))
    safety_ops.add_action(conn, rid(incident), actor=ACTOR,
                          action="Audit similar cabinets",
                          owner="Sam Field", due_on=date(2027, 5, 1))
    swept = safety_ops.sweep_overdue_actions(conn, actor=ACTOR,
                                             today=date(2027, 4, 4))
    assert swept["marked_overdue"] == 1
    summary = safety_ops.incident_summary(conn, rid(incident), date(2027, 4, 4))
    assert summary["notify_by"] == "2027-03-13T14:00:00Z"
    assert summary["actions"][0]["status"] == "overdue"
    assert summary["actions"][0]["days_overdue"] == 10
    assert summary["actions_verified_permille"] == 0


def test_safety_report_counts_late_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    incident = _report(conn, network)["incident"]
    safety_ops.notify_regulator(conn, rid(incident), actor=ACTOR,
                                at=OCCURRED + timedelta(hours=90))
    _report(conn, network, kind="near_miss", severity="minor",
            immediate_action=None, description="Loose cable cover")
    report = safety_ops.safety_report(conn, date(2027, 3, 1), date(2027, 3, 31))
    assert report["incidents"] == 2
    assert report["by_severity"] == {"major": 1, "minor": 1}
    assert report["late_notifications"] == 1
    empty = safety_ops.safety_report(conn, date(2028, 1, 1), date(2028, 1, 31))
    assert empty["incidents"] == 0
    assert empty["actions_verified_permille"] is None


def test_safety_cli_round_trip(db_path: Path) -> None:
    site = cli_json(db_path, "site", "create", "--name", "Safety Yard",
                    "--code", "SAFETY", "--grid-capacity-kw", "300",
                    "--status", "active")
    reported = cli_json(
        db_path, "safety-incident", "log", "--site-id", str(site["id"]),
        "--kind", "near_miss", "--severity", "moderate",
        "--occurred-at", "2027-03-10T14:00:00Z",
        "--description", "Forklift crossed pedestrian walkway",
        "--reported-by", "Sam Field", "--at", "2027-03-10T15:00:00Z")
    incident_id = reported["incident"]["id"]
    assert reported["notify_by"] == "2027-03-17T14:00:00Z"
    cli_json(db_path, "safety-incident", "investigate", str(incident_id),
             "--investigator", "Priya Nair")
    cli_json(db_path, "safety-incident", "root-cause", str(incident_id),
             "--root-cause", "Walkway markings faded at crossing")
    action = cli_json(db_path, "safety-incident", "add-action",
                      str(incident_id), "--action", "Repaint crossing",
                      "--owner", "Jo Hands", "--due-on", "2027-04-01")
    cli_json(db_path, "corrective-action", "complete", str(action["id"]),
             "--done-on", "2027-03-28", "--evidence", "Photo of crossing")
    cli_json(db_path, "corrective-action", "verify", str(action["id"]),
             "--verified-by", "Priya Nair", "--verified-on", "2027-03-29")
    cli_json(db_path, "safety-incident", "notify-regulator", str(incident_id),
             "--at", "2027-03-12T09:00:00Z")
    closed = cli_json(db_path, "safety-incident", "close", str(incident_id),
                      "--closed-on", "2027-03-30")
    assert closed["status"] == "closed"


def test_safety_guard_paths(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    with pytest.raises(ValidationError) as kind:
        _report(conn, network, kind="meteor")
    assert kind.value.code == "bad_incident_kind"
    with pytest.raises(ValidationError) as severity:
        _report(conn, network, severity="catastrophic")
    assert severity.value.code == "bad_severity"
    other_site = make(conn, "site", name="Elsewhere", code="ELSE",
                      grid_capacity_kw=100, status="active")
    with pytest.raises(StateError) as wrong_site:
        _report(conn, network, site_id=rid(other_site),
                charge_point_id=rid(network["charge_point"]))
    assert wrong_site.value.code == "point_not_at_site"
    incident = _report(conn, network)["incident"]
    with pytest.raises(StateError) as cause_early:
        safety_ops.record_root_cause(conn, rid(incident), actor=ACTOR,
                                     root_cause="Too soon")
    assert cause_early.value.code == "incident_not_investigating"
    with pytest.raises(StateError) as action_early:
        safety_ops.add_action(conn, rid(incident), actor=ACTOR,
                              action="Fix it", owner="Jo Hands",
                              due_on=date(2027, 4, 1))
    assert action_early.value.code == "incident_not_open_for_actions"
    safety_ops.start_investigation(conn, rid(incident), actor=ACTOR,
                                   investigator="Priya Nair")
    with pytest.raises(StateError) as reinvestigate:
        safety_ops.start_investigation(conn, rid(incident), actor=ACTOR,
                                       investigator="Priya Nair")
    assert reinvestigate.value.code == "incident_not_reported"
    safety_ops.record_root_cause(conn, rid(incident), actor=ACTOR,
                                 root_cause="Procedure gap")
    action = safety_ops.add_action(conn, rid(incident), actor=ACTOR,
                                   action="Rewrite procedure",
                                   owner="Jo Hands", due_on=date(2027, 4, 1))
    with pytest.raises(StateError) as verify_early:
        safety_ops.verify_action(conn, rid(action), actor=ACTOR,
                                 verified_by="Priya Nair",
                                 verified_on=date(2027, 3, 20))
    assert verify_early.value.code == "action_not_done"
    safety_ops.complete_action(conn, rid(action), actor=ACTOR,
                               done_on=date(2027, 3, 25),
                               evidence="New procedure published")
    with pytest.raises(StateError) as recomplete:
        safety_ops.complete_action(conn, rid(action), actor=ACTOR,
                                   done_on=date(2027, 3, 26),
                                   evidence="again")
    assert recomplete.value.code == "action_not_open"
    safety_ops.verify_action(conn, rid(action), actor=ACTOR,
                             verified_by="Priya Nair",
                             verified_on=date(2027, 3, 27))
    with pytest.raises(StateError) as unnotified:
        safety_ops.close_incident(conn, rid(incident), actor=ACTOR,
                                  closed_on=date(2027, 3, 28))
    assert unnotified.value.code == "notification_missing"
