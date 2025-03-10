"""Workplace charging operations: schemes and monthly allowances.

Usage for an allowance month is summed from completed sessions
by the enrolled customer at the scheme's site. Closing a period
freezes used, overage and its price; an open period can be
previewed with the same arithmetic so staff see the month live.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def create_scheme(conn: sqlite3.Connection, *, actor: str, site_id: int,
                  employer_name: str, monthly_allowance_mwh: int,
                  starts_on: date, overage_cents_per_kwh: int = 0,
                  ends_on: date | None = None) -> Record:
    """Create a draft workplace scheme at a site."""
    employer = require_text(employer_name, "a scheme names its employer",
                            code="blank_employer")
    if monthly_allowance_mwh < 1:
        raise ValidationError("the monthly allowance must be positive",
                              code="bad_allowance")
    if overage_cents_per_kwh < 0:
        raise ValidationError("overage price must not be negative",
                              code="bad_overage_price")
    if ends_on is not None and ends_on < starts_on:
        raise ValidationError("a scheme cannot end before it starts",
                              code="scheme_ends_before_start")
    with transaction(conn):
        scheme_site = load(conn, "site", site_id)
        return insert(conn, "workplace_scheme", actor,
                      site_id=as_int(scheme_site, "id"), status="draft",
                      employer_name=employer,
                      monthly_allowance_mwh=monthly_allowance_mwh,
                      overage_cents_per_kwh=overage_cents_per_kwh,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat() if ends_on else None)


def set_scheme_status(conn: sqlite3.Connection, scheme_id: int, *,
                      actor: str, status: str,
                      reason: str | None = None) -> Record:
    """Activate, suspend or end a workplace scheme."""
    if status not in ("active", "suspended", "ended"):
        raise ValidationError(f"cannot move a scheme to {status!r}",
                              code="bad_scheme_status")
    with transaction(conn):
        scheme = load(conn, "workplace_scheme", scheme_id)
        current = require_status(
            scheme, "workplace_scheme",
            ("draft", "active", "suspended", "ended"), "move")
        if current == status:
            raise StateError(f"scheme {scheme_id} is already {status}",
                             code="scheme_unchanged")
        if current == "ended":
            raise StateError(f"scheme {scheme_id} has ended",
                             code="scheme_ended")
        scheme_values: dict[str, object] = {"status": status}
        if status == "suspended":
            scheme_values["suspend_reason"] = require_text(
                reason or "", "suspending a scheme states why",
                code="blank_suspend_reason")
        if status == "active":
            scheme_values["suspend_reason"] = None
        return apply(conn, "workplace_scheme", scheme_id, actor,
                     **scheme_values)


def enrol_employee(conn: sqlite3.Connection, scheme_id: int, *,
                   actor: str, customer_id: int, employee_ref: str,
                   enrolled_on: date) -> Record:
    """Enrol an employee; one live enrolment per scheme customer."""
    employee_ref = require_text(employee_ref,
                                "an enrolment carries the employee ref",
                                code="blank_employee_ref")
    with transaction(conn):
        scheme = load(conn, "workplace_scheme", scheme_id)
        require_status(scheme, "workplace_scheme", ("active",),
                       "enrol into")
        enrolled_customer = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM workplace_enrolments"
            " WHERE workplace_scheme_id = ? AND customer_id = ?"
            " AND status IN ('pending', 'active', 'paused')",
            (scheme_id, as_int(enrolled_customer, "id"))).fetchone()
        if live is not None:
            raise StateError(f"customer {customer_id} already has "
                             f"enrolment {live['id']} in this scheme",
                             code="already_enrolled")
        return insert(conn, "workplace_enrolment", actor,
                      workplace_scheme_id=scheme_id,
                      customer_id=customer_id, status="pending",
                      employee_ref=employee_ref,
                      enrolled_on=enrolled_on.isoformat())


def set_enrolment_status(conn: sqlite3.Connection, enrolment_id: int, *,
                         actor: str, status: str,
                         on: date | None = None,
                         reason: str | None = None) -> Record:
    """Activate, pause or end an employee enrolment."""
    if status not in ("active", "paused", "left"):
        raise ValidationError(f"cannot move an enrolment to {status!r}",
                              code="bad_enrolment_status")
    with transaction(conn):
        enrolment = load(conn, "workplace_enrolment", enrolment_id)
        current = require_status(
            enrolment, "workplace_enrolment",
            ("pending", "active", "paused", "left"), "move")
        if current == status:
            raise StateError(f"enrolment {enrolment_id} is already "
                             f"{status}", code="enrolment_unchanged")
        if current == "left":
            raise StateError(f"enrolment {enrolment_id} has left",
                             code="enrolment_left")
        enrolment_values: dict[str, object] = {"status": status}
        if status == "paused":
            enrolment_values["pause_reason"] = require_text(
                reason or "", "pausing an enrolment states why",
                code="blank_pause_reason")
        if status == "active":
            enrolment_values["pause_reason"] = None
        if status == "left":
            if on is None:
                raise ValidationError("leaving records the date",
                                      code="blank_left_on")
            enrolment_values["left_on"] = on.isoformat()
        return apply(conn, "workplace_enrolment", enrolment_id, actor,
                     **enrolment_values)

