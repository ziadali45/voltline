"""Commissioning: check attempts, readiness, acceptance side effects."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest

from conftest import ACTOR, make, status_of
from voltline.domain import commissioning_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

T0 = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)
REQUIRED = ("electrical", "earthing", "metering", "safety")


def _project(conn: sqlite3.Connection, network: dict[str, Record],
             **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "contractor": "VoltBuild Ltd", "planned_on": date(2027, 3, 15)}
    values.update(kw)
    return commissioning_ops.open_project(conn, **values)  # type: ignore[arg-type]


def _pass(conn: sqlite3.Connection, project_id: int, kind: str,
          **kw: object) -> Record:
    check = commissioning_ops.schedule_check(
        conn, project_id, actor=ACTOR, kind=kind)
    values: dict[str, object] = {
        "actor": ACTOR, "result": "passed", "checker": "Inspector Rao",
        "at": T0, "measured_value": "within tolerance"}
    values.update(kw)
    return commissioning_ops.record_check_result(
        conn, rid(check), **values)  # type: ignore[arg-type]


def _pass_required(conn: sqlite3.Connection, project_id: int) -> None:
    for kind in REQUIRED:
        _pass(conn, project_id, kind)


def test_open_project_scope_and_duplicate_guard(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network,
                       charge_point_id=rid(network["charge_point"]))
    assert (project["status"], project["contractor"]) == ("planned", "VoltBuild Ltd")
    with pytest.raises(StateError) as duplicate:
        _project(conn, network, charge_point_id=rid(network["charge_point"]))
    assert duplicate.value.code == "project_already_open"
    other_site = make(conn, "site")
    with pytest.raises(StateError) as mismatch:
        _project(conn, network, site_id=rid(other_site),
                 charge_point_id=rid(network["charge_point"]))
    assert mismatch.value.code == "charge_point_site"
    site_wide = _project(conn, network)
    assert site_wide["charge_point_id"] is None


def test_failed_check_recheck_attempts_and_readiness(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    earth = commissioning_ops.schedule_check(
        conn, rid(project), actor=ACTOR, kind="earthing")
    assert earth["attempt"] == 1
    with pytest.raises(StateError) as pending:
        commissioning_ops.schedule_check(
            conn, rid(project), actor=ACTOR, kind="earthing")
    assert pending.value.code == "check_pending"
    commissioning_ops.record_check_result(
        conn, rid(earth), actor=ACTOR, result="failed", checker="Inspector Rao",
        at=T0, measured_value="212 ohm", notes="earth rod corroded at clamp")
    readiness = commissioning_ops.project_readiness(conn, rid(project))
    assert readiness["failed_kinds"] == ["earthing"]
    assert readiness["missing_required"] == ["electrical", "metering", "safety"]
    assert readiness["ready"] is False
    recheck = commissioning_ops.schedule_check(
        conn, rid(project), actor=ACTOR, kind="earthing")
    assert recheck["attempt"] == 2
    commissioning_ops.record_check_result(
        conn, rid(recheck), actor=ACTOR, result="passed",
        checker="Inspector Rao", at=T0 + timedelta(days=2),
        measured_value="18 ohm")
    after = commissioning_ops.project_readiness(conn, rid(project))
    assert after["failed_kinds"] == []
    assert after["required_satisfied"] == 1
    with pytest.raises(StateError) as passed:
        commissioning_ops.schedule_check(
            conn, rid(project), actor=ACTOR, kind="earthing")
    assert passed.value.code == "check_already_passed"


def test_safety_evidence_cannot_be_waived_but_signage_can(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    project = _project(conn, network)
    safety = commissioning_ops.schedule_check(
        conn, rid(project), actor=ACTOR, kind="safety")
    with pytest.raises(StateError) as waive:
        commissioning_ops.record_check_result(
            conn, rid(safety), actor=ACTOR, result="waived",
            checker="Inspector Rao", at=T0, notes="looks fine")
    assert waive.value.code == "check_not_waivable"
    signage = commissioning_ops.schedule_check(
        conn, rid(project), actor=ACTOR, kind="signage")
    with pytest.raises(ValidationError) as unjustified:
        commissioning_ops.record_check_result(
            conn, rid(signage), actor=ACTOR, result="waived",
            checker="Inspector Rao", at=T0)
    assert unjustified.value.code == "blank_waiver"
    waived = commissioning_ops.record_check_result(
        conn, rid(signage), actor=ACTOR, result="waived",
        checker="Inspector Rao", at=T0,
        notes="bay markings painted, signs due with resurfacing")
    assert waived["status"] == "waived"
    with pytest.raises(StateError) as recorded:
        commissioning_ops.record_check_result(
            conn, rid(signage), actor=ACTOR, result="passed",
            checker="Inspector Rao", at=T0)
    assert recorded.value.code == "check_recorded"


def test_acceptance_requires_readiness_and_brings_site_live(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    planned_site = make(conn, "site", status="planned")
    project = _project(conn, network, site_id=rid(planned_site))
    _pass(conn, rid(project), "electrical")
    with pytest.raises(StateError) as not_ready:
        commissioning_ops.accept_project(
            conn, rid(project), actor=ACTOR, on=date(2027, 3, 14))
    assert not_ready.value.code == "project_not_ready"
    for kind in ("earthing", "metering", "safety"):
        _pass(conn, rid(project), kind)
    readiness = commissioning_ops.project_readiness(conn, rid(project))
    assert (readiness["ready"], readiness["required_satisfied"]) == (True, 4)
    accepted = commissioning_ops.accept_project(
        conn, rid(project), actor=ACTOR, on=date(2027, 3, 20))
    assert accepted["site_was_already_live"] is False
    assert accepted["days_late"] == 5
    assert status_of(conn, "site", rid(planned_site)) == "active"
    assert accepted["project"]["accepted_on"] == "2027-03-20"
    with pytest.raises(StateError):
        commissioning_ops.schedule_check(
            conn, rid(project), actor=ACTOR, kind="network")


