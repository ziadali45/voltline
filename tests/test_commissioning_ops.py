"""Commissioning: check attempts, readiness, acceptance side effects."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, run_json, status_of
from voltline.domain import commissioning_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid

T0 = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)
REQUIRED = ("electrical", "earthing", "metering", "safety")


def _project(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return commissioning_ops.open_project(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "contractor": "VoltBuild Ltd",
            "planned_on": date(2027, 3, 15),
            **kw,
        },
    )  # type: ignore[arg-type]


def _pass(conn: sqlite3.Connection, project_id: int, kind: str, **kw: object) -> Record:
    check = commissioning_ops.schedule_check(conn, project_id, actor=ACTOR, kind=kind)
    return commissioning_ops.record_check_result(
        conn,
        rid(check),
        **{
            "actor": ACTOR,
            "result": "passed",
            "checker": "Inspector Rao",
            "at": T0,
            "measured_value": "within tolerance",
            **kw,
        },
    )  # type: ignore[arg-type]


def _pass_required(conn: sqlite3.Connection, project_id: int) -> None:
    for kind in REQUIRED:
        _pass(conn, project_id, kind)


def test_open_project_scope_and_duplicate_guard(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network, charge_point_id=rid(network["charge_point"]))
    assert (project["status"], project["contractor"]) == ("planned", "VoltBuild Ltd")
    with pytest.raises(StateError) as duplicate:
        _project(conn, network, charge_point_id=rid(network["charge_point"]))
    assert duplicate.value.code == "project_already_open"
    other_site = make(conn, "site")
    with pytest.raises(StateError) as mismatch:
        _project(
            conn, network, site_id=rid(other_site), charge_point_id=rid(network["charge_point"])
        )
    assert mismatch.value.code == "charge_point_site"
    site_wide = _project(conn, network)
    assert site_wide["charge_point_id"] is None


def test_failed_check_recheck_attempts_and_readiness(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    earth = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    assert earth["attempt"] == 1
    with pytest.raises(StateError) as pending:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    assert pending.value.code == "check_pending"
    commissioning_ops.record_check_result(
        conn,
        rid(earth),
        actor=ACTOR,
        result="failed",
        checker="Inspector Rao",
        at=T0,
        measured_value="212 ohm",
        notes="earth rod corroded at clamp",
    )
    readiness = commissioning_ops.project_readiness(conn, rid(project))
    assert readiness["failed_kinds"] == ["earthing"]
    assert readiness["missing_required"] == ["electrical", "metering", "safety"]
    assert readiness["ready"] is False
    recheck = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    assert recheck["attempt"] == 2
    commissioning_ops.record_check_result(
        conn,
        rid(recheck),
        actor=ACTOR,
        result="passed",
        checker="Inspector Rao",
        at=T0 + timedelta(days=2),
        measured_value="18 ohm",
    )
    after = commissioning_ops.project_readiness(conn, rid(project))
    assert after["failed_kinds"] == []
    assert after["required_satisfied"] == 1
    with pytest.raises(StateError) as passed:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    assert passed.value.code == "check_already_passed"


def test_safety_evidence_cannot_be_waived_but_signage_can(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    safety = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="safety")
    with pytest.raises(StateError) as waive:
        commissioning_ops.record_check_result(
            conn,
            rid(safety),
            actor=ACTOR,
            result="waived",
            checker="Inspector Rao",
            at=T0,
            notes="looks fine",
        )
    assert waive.value.code == "check_not_waivable"
    signage = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="signage")
    with pytest.raises(ValidationError) as unjustified:
        commissioning_ops.record_check_result(
            conn, rid(signage), actor=ACTOR, result="waived", checker="Inspector Rao", at=T0
        )
    assert unjustified.value.code == "blank_waiver"
    waived = commissioning_ops.record_check_result(
        conn,
        rid(signage),
        actor=ACTOR,
        result="waived",
        checker="Inspector Rao",
        at=T0,
        notes="bay markings painted, signs due with resurfacing",
    )
    assert waived["status"] == "waived"
    with pytest.raises(StateError) as recorded:
        commissioning_ops.record_check_result(
            conn, rid(signage), actor=ACTOR, result="passed", checker="Inspector Rao", at=T0
        )
    assert recorded.value.code == "check_recorded"


def test_acceptance_requires_readiness_and_brings_site_live(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    planned_site = make(conn, "site", status="planned")
    project = _project(conn, network, site_id=rid(planned_site))
    _pass(conn, rid(project), "electrical")
    with pytest.raises(StateError) as not_ready:
        commissioning_ops.accept_project(conn, rid(project), actor=ACTOR, on=date(2027, 3, 14))
    assert not_ready.value.code == "project_not_ready"
    for kind in ("earthing", "metering", "safety"):
        _pass(conn, rid(project), kind)
    readiness = commissioning_ops.project_readiness(conn, rid(project))
    assert (readiness["ready"], readiness["required_satisfied"]) == (True, 4)
    accepted = commissioning_ops.accept_project(
        conn, rid(project), actor=ACTOR, on=date(2027, 3, 20)
    )
    assert accepted["site_was_already_live"] is False
    assert accepted["days_late"] == 5
    assert status_of(conn, "site", rid(planned_site)) == "active"
    assert accepted["project"]["accepted_on"] == "2027-03-20"
    with pytest.raises(StateError):
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="network")


def test_blocked_project_cannot_accept_until_unblocked(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    _pass_required(conn, rid(project))
    blocked = commissioning_ops.block_project(
        conn, rid(project), actor=ACTOR, reason="grid operator has not energised the feeder"
    )
    assert blocked["status"] == "blocked"
    with pytest.raises(StateError) as refused:
        commissioning_ops.accept_project(conn, rid(project), actor=ACTOR, on=date(2027, 3, 16))
    assert refused.value.code == "project_blocked"
    commissioning_ops.unblock_project(conn, rid(project), actor=ACTOR)
    accepted = commissioning_ops.accept_project(
        conn, rid(project), actor=ACTOR, on=date(2027, 3, 17)
    )
    assert accepted["site_was_already_live"] is True
    assert accepted["days_late"] == 2


def test_rejection_closes_project_and_frees_the_scope(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    rejected = commissioning_ops.reject_project(
        conn, rid(project), actor=ACTOR, reason="cable routes do not match the approved drawing"
    )
    assert rejected["status"] == "rejected"
    replacement = _project(conn, network, contractor="SecondCrew")
    assert replacement["contractor"] == "SecondCrew"
    history = commissioning_ops.site_commissioning_history(conn, rid(network["site"]))
    assert history["total_projects"] == 2
    assert history["accepted_projects"] == 0
    assert history["projects"][0]["project_id"] == rid(replacement)


def test_overdue_projects_name_the_missing_evidence(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network, planned_on=date(2027, 2, 1))
    _pass(conn, rid(project), "electrical")
    commissioning_ops.block_project(
        conn, rid(project), actor=ACTOR, reason="meter operator backlog"
    )
    fresh = _project(conn, network, site_id=rid(make(conn, "site")), planned_on=date(2027, 3, 10))
    report = commissioning_ops.overdue_projects(conn, date(2027, 3, 1))
    assert report["overdue_count"] == 1
    assert report["blocked_count"] == 1
    entry = report["overdue"][0]
    assert entry["project_id"] == rid(project)
    assert entry["days_overdue"] == 14
    assert entry["missing_required"] == ["earthing", "metering", "safety"]
    assert entry["blocked_reason"] == "meter operator backlog"
    assert rid(fresh) not in [p["project_id"] for p in report["overdue"]]


def test_commissioning_report_first_time_pass_rate(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    earth = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    commissioning_ops.record_check_result(
        conn,
        rid(earth),
        actor=ACTOR,
        result="failed",
        checker="Inspector Rao",
        at=T0,
        notes="rod corroded",
    )
    recheck = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    commissioning_ops.record_check_result(
        conn,
        rid(recheck),
        actor=ACTOR,
        result="passed",
        checker="Inspector Rao",
        at=T0 + timedelta(days=1),
    )
    for kind in ("electrical", "metering", "safety"):
        _pass(conn, rid(project), kind, at=T0 + timedelta(days=1))
    commissioning_ops.accept_project(conn, rid(project), actor=ACTOR, on=date(2027, 3, 18))
    report = commissioning_ops.commissioning_report(conn, date(2027, 3, 1), date(2027, 3, 31))
    assert report["projects_planned"] == 1
    assert report["by_status"] == {"accepted": 1}
    assert report["checks_recorded"] == 5
    assert report["first_time_pass_permille"] == 750
    assert report["median_days_late"] == 3
    assert report["by_kind"]["earthing"] == {"failed": 1, "passed": 1}


def test_commissioning_cli_round_trip(db_path: Path) -> None:
    site = cli_json(
        db_path,
        "site",
        "create",
        "--name",
        "Depot Yard",
        "--code",
        "DEPOT",
        "--grid-capacity-kw",
        "600",
        "--status",
        "planned",
    )
    project = cli_json(
        db_path,
        "commissioning-project",
        "open",
        "--site-id",
        str(site["id"]),
        "--contractor",
        "VoltBuild Ltd",
        "--planned-on",
        "2027-03-15",
    )
    for kind in REQUIRED:
        check = cli_json(
            db_path, "commissioning-project", "schedule-check", str(project["id"]), "--kind", kind
        )
        cli_json(
            db_path,
            "commissioning-check",
            "record",
            str(check["id"]),
            "--result",
            "passed",
            "--checker",
            "Inspector Rao",
            "--at",
            "2027-03-10T09:00:00Z",
            "--measured-value",
            "ok",
        )
    readiness = cli_json(db_path, "commissioning-project", "readiness", str(project["id"]))
    assert readiness["ready"] is True
    accepted = cli_json(
        db_path, "commissioning-project", "accept", str(project["id"]), "--on", "2027-03-15"
    )
    assert accepted["days_late"] == 0
    history = cli_json(db_path, "site", "commissioning-history", str(site["id"]))
    assert history["site_status"] == "active"
    assert history["accepted_projects"] == 1


def test_commissioning_guard_paths(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    project = _project(conn, network)
    with pytest.raises(ValidationError) as kind:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="vibes")
    assert kind.value.code == "bad_check_kind"
    check = commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="electrical")
    with pytest.raises(StateError) as pending:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="electrical")
    assert pending.value.code == "check_pending"
    with pytest.raises(ValidationError) as result:
        commissioning_ops.record_check_result(
            conn, rid(check), actor=ACTOR, result="shrug", checker="Inspector Rao", at=T0
        )
    assert result.value.code == "bad_check_result"
    with pytest.raises(ValidationError) as failure_notes:
        commissioning_ops.record_check_result(
            conn, rid(check), actor=ACTOR, result="failed", checker="Inspector Rao", at=T0
        )
    assert failure_notes.value.code == "blank_failure"
    commission_ops_result = commissioning_ops.record_check_result(
        conn,
        rid(check),
        actor=ACTOR,
        result="passed",
        checker="Inspector Rao",
        at=T0,
        measured_value="0.4 ohm",
    )
    assert commission_ops_result["status"] == "passed"
    with pytest.raises(StateError) as recorded:
        commissioning_ops.record_check_result(
            conn, rid(check), actor=ACTOR, result="passed", checker="Inspector Rao", at=T0
        )
    assert recorded.value.code == "check_recorded"
    with pytest.raises(StateError) as passed:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="electrical")
    assert passed.value.code == "check_already_passed"
    with pytest.raises(StateError) as not_blocked:
        commissioning_ops.unblock_project(conn, rid(project), actor=ACTOR)
    assert not_blocked.value.code == "not_blocked"
    with pytest.raises(ValidationError) as grace:
        commissioning_ops.overdue_projects(conn, date(2027, 4, 1), grace_days=-1)
    assert grace.value.code == "bad_grace"
    commissioning_ops.reject_project(
        conn, rid(project), actor=ACTOR, reason="Evidence chain broken"
    )
    with pytest.raises(StateError) as closed:
        commissioning_ops.schedule_check(conn, rid(project), actor=ACTOR, kind="earthing")
    assert closed.value.code == "project_closed"
    with pytest.raises(StateError) as block_closed:
        commissioning_ops.block_project(conn, rid(project), actor=ACTOR, reason="late")
    assert block_closed.value.code == "project_closed"


def test_commissioning_trend_empty_estate(conn: sqlite3.Connection) -> None:
    commissioning_trend = commissioning_ops.commissioning_trend(conn, *DECEMBER)
    assert commissioning_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert commissioning_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert commissioning_trend["period_days"] == 31
    assert commissioning_trend["projects_planned_current"] == 0
    assert commissioning_trend["projects_planned_delta"] == 0
    assert commissioning_trend["checks_recorded_current"] == 0
    assert commissioning_trend["checks_recorded_delta"] == 0
    assert commissioning_trend["metrics_up"] == 0
    assert commissioning_trend["metrics_down"] == 0
    assert commissioning_trend["metrics_flat"] == 2


def test_commissioning_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as commissioning_trend_refusal:
        commissioning_ops.commissioning_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert commissioning_trend_refusal.value.code == "bad_period"


def test_commissioning_trend_cli(db_path: Path) -> None:
    commissioning_trend_code, commissioning_trend_payload, commissioning_trend_err = run_json(
        db_path, "commissioning-project", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert commissioning_trend_code == 0, commissioning_trend_err
    assert isinstance(commissioning_trend_payload, dict)
    assert commissioning_trend_payload["period_days"] == 31
    assert commissioning_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert commissioning_trend_payload["metrics_flat"] == 2
