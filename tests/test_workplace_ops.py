"""Workplace: scheme lifecycle, allowance use and overage."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, completed_session
from voltline.domain import workplace_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _scheme(conn: sqlite3.Connection, network: dict[str, Record],
            **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "employer_name": "Harbour Logistics",
        "monthly_allowance_mwh": 30_000_000,
        "overage_cents_per_kwh": 50, "starts_on": date(2026, 12, 1),
        **kw}
    scheme = workplace_ops.create_scheme(
        conn, **values)  # type: ignore[arg-type]
    return workplace_ops.set_scheme_status(
        conn, rid(scheme), actor=ACTOR, status="active")


def _enrolled(conn: sqlite3.Connection, network: dict[str, Record],
              scheme: Record | None = None) -> Record:
    scheme = scheme or _scheme(conn, network)
    enrolment = workplace_ops.enrol_employee(
        conn, rid(scheme), actor=ACTOR,
        customer_id=rid(network["customer"]), employee_ref="EMP-42",
        enrolled_on=date(2026, 12, 1))
    return workplace_ops.set_enrolment_status(
        conn, rid(enrolment), actor=ACTOR, status="active")


def _period(conn: sqlite3.Connection, enrolment: Record) -> Record:
    return workplace_ops.open_period(
        conn, rid(enrolment), actor=ACTOR,
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))


def test_scheme_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scheme = workplace_ops.create_scheme(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        employer_name="Harbour Logistics",
        monthly_allowance_mwh=30_000_000, starts_on=date(2026, 12, 1))
    assert scheme["status"] == "draft"
    with pytest.raises(StateError, match="enrol into"):
        workplace_ops.enrol_employee(
            conn, rid(scheme), actor=ACTOR,
            customer_id=rid(network["customer"]), employee_ref="EMP-1",
            enrolled_on=date(2026, 12, 1))
    workplace_ops.set_scheme_status(
        conn, rid(scheme), actor=ACTOR, status="active")
    with pytest.raises(ValidationError) as reason:
        workplace_ops.set_scheme_status(
            conn, rid(scheme), actor=ACTOR, status="suspended")
    assert reason.value.code == "blank_suspend_reason"
    suspended = workplace_ops.set_scheme_status(
        conn, rid(scheme), actor=ACTOR, status="suspended",
        reason="site refurbishment")
    assert suspended["status"] == "suspended"


def test_enrolment_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scheme = _scheme(conn, network)
    enrolment = _enrolled(conn, network, scheme)
    with pytest.raises(StateError) as duplicate:
        workplace_ops.enrol_employee(
            conn, rid(scheme), actor=ACTOR,
            customer_id=rid(network["customer"]), employee_ref="EMP-43",
            enrolled_on=date(2026, 12, 2))
    assert duplicate.value.code == "already_enrolled"
    paused = workplace_ops.set_enrolment_status(
        conn, rid(enrolment), actor=ACTOR, status="paused",
        reason="parental leave")
    assert paused["status"] == "paused"
    with pytest.raises(StateError, match="open allowance"):
        _period(conn, enrolment)
    workplace_ops.set_enrolment_status(
        conn, rid(enrolment), actor=ACTOR, status="active")
    left = workplace_ops.set_enrolment_status(
        conn, rid(enrolment), actor=ACTOR, status="left",
        on=date(2027, 1, 15))
    assert left["left_on"] == "2027-01-15"


def test_allowance_preview_and_close(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _enrolled(conn, network)
    period = _period(conn, enrolment)
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11)
    preview = workplace_ops.preview_period(conn, rid(period))
    # Two 20 kWh sessions against a 30 kWh allowance.
    assert preview["used_mwh"] == 40_000_000
    assert preview["overage_mwh"] == 10_000_000
    assert preview["overage_cents"] == 500
    assert preview["session_count"] == 2
    closed = workplace_ops.close_period(conn, rid(period), actor=ACTOR)
    assert closed["status"] == "exceeded"
    assert closed["overage_cents"] == 500
    with pytest.raises(StateError, match="close"):
        workplace_ops.close_period(conn, rid(period), actor=ACTOR)

