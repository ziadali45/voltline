"""Technicians: certification gates, roster overlap, lead coverage."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest

from conftest import ACTOR
from voltline.domain import technician_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

MONDAY = datetime(2027, 5, 3, 8, 0, tzinfo=UTC)


def _technician(conn: sqlite3.Connection, network: dict[str, Record],
                code: str = "TECH-01", **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "name": "Sam Field", "employee_code": code,
        "base_site_id": rid(network["site"]), "joined_on": date(2026, 1, 5)}
    values.update(kw)
    return technician_ops.register_technician(conn, **values)  # type: ignore[arg-type]


def _certify(conn: sqlite3.Connection, technician_id: int,
             kind: str = "high_voltage", expires: date = date(2028, 5, 1)) -> Record:
    return technician_ops.add_certification(
        conn, technician_id, actor=ACTOR, kind=kind,
        issued_on=date(2026, 5, 1), expires_on=expires,
        issuer="National Electrical Board",
        certificate_reference=f"CERT-{kind}-{technician_id}")


def _shift(conn: sqlite3.Connection, network: dict[str, Record],
           technician_id: int, starts: datetime = MONDAY, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "technician_id": technician_id,
        "site_id": rid(network["site"]), "role": "lead",
        "starts_at": starts, "ends_at": starts + timedelta(hours=8)}
    values.update(kw)
    return technician_ops.schedule_shift(conn, **values)  # type: ignore[arg-type]


def test_register_and_employee_code_uniqueness(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    assert (sam["status"], sam["employee_code"]) == ("active", "TECH-01")
    with pytest.raises(StateError) as clash:
        _technician(conn, network, name="Other Sam")
    assert clash.value.code == "employee_code_taken"
    leave = technician_ops.set_technician_status(
        conn, rid(sam), actor=ACTOR, status="on_leave")
    assert leave["status"] == "on_leave"
    with pytest.raises(StateError) as rostered:
        _shift(conn, network, rid(sam))
    assert rostered.value.code == "technician_not_active"


def test_certification_overlap_and_revocation(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    cert = _certify(conn, rid(sam))
    with pytest.raises(StateError) as overlap:
        _certify(conn, rid(sam), expires=date(2029, 1, 1))
    assert overlap.value.code == "certification_overlap"
    metering = _certify(conn, rid(sam), kind="metering")
    assert metering["kind"] == "metering"
    revoked = technician_ops.revoke_certification(
        conn, rid(cert), actor=ACTOR, reason="assessment fraud confirmed")
    assert revoked["status"] == "revoked"
    replacement = _certify(conn, rid(sam), expires=date(2029, 6, 1))
    assert replacement["status"] == "valid"
    with pytest.raises(ValidationError) as term:
        technician_ops.add_certification(
            conn, rid(sam), actor=ACTOR, kind="first_aid",
            issued_on=date(2027, 1, 1), expires_on=date(2027, 1, 1),
            issuer="Red Cross", certificate_reference="FA-1")
    assert term.value.code == "bad_certification_term"


def test_shift_requires_covering_certification(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    with pytest.raises(StateError) as uncertified:
        _shift(conn, network, rid(sam), required_certification="high_voltage")
    assert uncertified.value.code == "certification_missing"
    _certify(conn, rid(sam), expires=date(2027, 5, 3))
    covered = _shift(conn, network, rid(sam),
                     required_certification="high_voltage")
    assert covered["status"] == "scheduled"
    with pytest.raises(StateError) as beyond:
        _shift(conn, network, rid(sam), starts=MONDAY + timedelta(days=7),
               required_certification="high_voltage")
    assert beyond.value.code == "certification_missing"


def test_shift_overlap_and_length_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    _shift(conn, network, rid(sam))
    with pytest.raises(StateError) as overlap:
        _shift(conn, network, rid(sam), starts=MONDAY + timedelta(hours=4),
               role="technician")
    assert overlap.value.code == "shift_overlap"
    adjacent = _shift(conn, network, rid(sam),
                      starts=MONDAY + timedelta(hours=8), role="technician")
    assert adjacent["role"] == "technician"
    with pytest.raises(ValidationError) as marathon:
        _shift(conn, network, rid(sam), starts=MONDAY + timedelta(days=2),
               ends_at=MONDAY + timedelta(days=2, hours=17))
    assert marathon.value.code == "shift_too_long"


def test_shift_outcomes_and_attendance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    worked = _shift(conn, network, rid(sam))
    missed = _shift(conn, network, rid(sam), starts=MONDAY + timedelta(days=1))
    cancelled = _shift(conn, network, rid(sam), starts=MONDAY + timedelta(days=2))
    with pytest.raises(ValidationError) as early:
        technician_ops.complete_shift(
            conn, rid(worked), actor=ACTOR, at=MONDAY - timedelta(hours=1))
    assert early.value.code == "complete_before_start"
    technician_ops.complete_shift(
        conn, rid(worked), actor=ACTOR, at=MONDAY + timedelta(hours=8))
    technician_ops.mark_no_show(conn, rid(missed), actor=ACTOR)
    technician_ops.cancel_shift(conn, rid(cancelled), actor=ACTOR)
    summary = technician_ops.technician_summary(
        conn, rid(sam), date(2027, 5, 3))
    assert summary["shifts_by_status"] == {
        "completed": 1, "no_show": 1, "cancelled": 1}
    assert summary["attendance_permille"] == 500
    assert summary["next_shift"] is None
    with pytest.raises(StateError) as closed:
        technician_ops.complete_shift(conn, rid(worked), actor=ACTOR)
    assert closed.value.code == "shift_not_scheduled"


def test_leaving_with_future_shifts_refuses(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sam = _technician(conn, network)
    shift = _shift(conn, network, rid(sam))
    with pytest.raises(StateError) as rostered:
        technician_ops.set_technician_status(
            conn, rid(sam), actor=ACTOR, status="left")
    assert rostered.value.code == "technician_has_shifts"
    technician_ops.cancel_shift(conn, rid(shift), actor=ACTOR)
    left = technician_ops.set_technician_status(
        conn, rid(sam), actor=ACTOR, status="left")
    assert left["status"] == "left"
    with pytest.raises(StateError) as certifying:
        _certify(conn, rid(sam))
    assert certifying.value.code == "technician_left"


