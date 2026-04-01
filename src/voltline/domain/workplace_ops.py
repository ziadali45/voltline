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
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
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


def open_period(conn: sqlite3.Connection, enrolment_id: int, *,
                actor: str, period_start: date, period_end: date) -> Record:
    """Open an allowance month at the scheme's allowance."""
    checked_period(period_start, period_end)
    with transaction(conn):
        enrolment = load(conn, "workplace_enrolment", enrolment_id)
        require_status(enrolment, "workplace_enrolment", ("active",),
                       "open allowance periods for")
        scheme = load(conn, "workplace_scheme", as_int(enrolment, "workplace_scheme_id"))
        overlap = conn.execute(
            "SELECT id FROM allowance_periods"
            " WHERE workplace_enrolment_id = ? AND period_start <= ?"
            " AND period_end >= ?", (enrolment_id, period_end.isoformat(),
             period_start.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(f"allowance period {overlap['id']} overlaps "
                             "this month", code="period_overlap")
        return insert(conn, "allowance_period", actor,
                      workplace_enrolment_id=enrolment_id, status="open",
                      period_start=period_start.isoformat(), period_end=period_end.isoformat(),
                      allowance_mwh=as_int(scheme,
                                           "monthly_allowance_mwh"),
                      used_mwh=0, overage_mwh=0, overage_cents=0,
                      session_count=0)


def _usage(conn: sqlite3.Connection, period: Record) -> tuple[int, int]:
    enrolment = load(conn, "workplace_enrolment", as_int(period, "workplace_enrolment_id"))
    scheme = load(conn, "workplace_scheme", as_int(enrolment, "workplace_scheme_id"))
    row = conn.execute(
        "SELECT COUNT(*) AS sessions," " COALESCE(SUM(s.energy_mwh), 0) AS energy"
        " FROM sessions s JOIN connectors c ON c.id = s.connector_id"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " WHERE cp.site_id = ? AND s.customer_id = ?"
        " AND s.status = 'completed'"
        " AND substr(s.started_at, 1, 10) >= ?" " AND substr(s.started_at, 1, 10) <= ?",
        (as_int(scheme, "site_id"), as_int(enrolment, "customer_id"),
         str(period["period_start"]), str(period["period_end"]))).fetchone()
    return int(row["sessions"]), int(row["energy"])


def _overage_cents(conn: sqlite3.Connection, period: Record,
                   overage_mwh: int) -> int:
    enrolment = load(conn, "workplace_enrolment", as_int(period, "workplace_enrolment_id"))
    scheme = load(conn, "workplace_scheme", as_int(enrolment, "workplace_scheme_id"))
    return round_ratio(
        overage_mwh * as_int(scheme, "overage_cents_per_kwh"), 1_000_000)


def preview_period(conn: sqlite3.Connection, period_id: int) -> Record:
    """Live usage of an allowance period from completed sessions."""
    period = load(conn, "allowance_period", period_id)
    sessions, used = _usage(conn, period)
    allowance = as_int(period, "allowance_mwh")
    overage = max(0, used - allowance)
    return {"period_id": period_id, "status": period["status"],
            "period_start": period["period_start"],
            "period_end": period["period_end"],
            "allowance_mwh": allowance, "used_mwh": used, "remaining_mwh": max(0, allowance - used),
            "overage_mwh": overage,
            "overage_cents": _overage_cents(conn, period, overage),
            "session_count": sessions,
            "used_permille": permille_of(used, allowance)}


def close_period(conn: sqlite3.Connection, period_id: int, *, actor: str) -> Record:
    """Close an allowance month, freezing usage and overage."""
    with transaction(conn):
        period = load(conn, "allowance_period", period_id)
        require_status(period, "allowance_period", ("open",), "close")
        sessions, used = _usage(conn, period)
        allowance = as_int(period, "allowance_mwh")
        overage = max(0, used - allowance)
        return apply(conn, "allowance_period", period_id, actor,
                     status="exceeded" if overage else "closed",
                     used_mwh=used, overage_mwh=overage,
                     overage_cents=_overage_cents(conn, period, overage),
                     session_count=sessions)


def scheme_summary(conn: sqlite3.Connection, scheme_id: int, today: date) -> Record:
    """One scheme: enrolments, allowance use and overage owed."""
    scheme = load(conn, "workplace_scheme", scheme_id)
    enrolments = conn.execute(
        "SELECT status, COUNT(*) AS n FROM workplace_enrolments"
        " WHERE workplace_scheme_id = ? GROUP BY status",
        (scheme_id,)).fetchall()
    periods = conn.execute(
        "SELECT p.status AS status, COUNT(*) AS n,"
        " SUM(p.used_mwh) AS used,"
        " SUM(p.overage_cents) AS overage"
        " FROM allowance_periods p"
        " JOIN workplace_enrolments e"
        " ON e.id = p.workplace_enrolment_id"
        " WHERE e.workplace_scheme_id = ? GROUP BY p.status",
        (scheme_id,)).fetchall()
    return {"scheme_id": scheme_id,
            "employer_name": scheme["employer_name"],
            "status": scheme["status"],
            "today": today.isoformat(),
            "monthly_allowance_mwh": as_int(
                scheme, "monthly_allowance_mwh"),
            "enrolments": sum(int(row["n"])
                              for row in enrolments),
            "enrolments_by_status": grouped_counts(enrolments),
            "periods": sum(int(row["n"]) for row in periods),
            "periods_by_status": grouped_counts(periods),
            "used_mwh": sum(int(row["used"]) for row in periods),
            "overage_cents": sum(int(row["overage"])
                                 for row in periods)}


def periods_closing(conn: sqlite3.Connection, today: date, *, within_days: int = 14) -> Record:
    """Open allowance periods ending inside the horizon."""
    period_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT p.id, p.period_end, e.employee_ref, s.employer_name"
        " FROM allowance_periods p"
        " JOIN workplace_enrolments e ON e.id = p.workplace_enrolment_id"
        " JOIN workplace_schemes s ON s.id = e.workplace_scheme_id"
        " WHERE p.status = 'open' AND p.period_end <= ?"
        " ORDER BY p.period_end, p.id",
        (period_horizon.isoformat(),)).fetchall()
    closing = [{"period_id": int(row["id"]),
                "period_end": str(row["period_end"]),
                "employee_ref": str(row["employee_ref"]),
                "employer_name": str(row["employer_name"]),
                "overdue": str(row["period_end"]) < today.isoformat()}
               for row in rows]
    return {**horizon_window(today, within_days), "closing": closing, "period_count": len(closing)}


def workplace_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Allowance use and overage for periods ending in range."""
    workplace_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(allowance_mwh) AS allowance,"
        " SUM(used_mwh) AS used, SUM(overage_mwh) AS overage,"
        " SUM(overage_cents) AS overage_cents,"
        " SUM(session_count) AS sessions FROM allowance_periods"
        " WHERE period_end >= ? AND period_end <= ? GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    schemes = conn.execute(
        "SELECT status, COUNT(*) AS n FROM workplace_schemes"
        " GROUP BY status").fetchall()
    allowance = sum(int(row["allowance"]) for row in rows)
    used = sum(int(row["used"]) for row in rows)
    return {"period": workplace_period,
            "periods": sum(int(row["n"]) for row in rows),
            "by_status": grouped_counts(rows), "allowance_mwh": allowance, "used_mwh": used,
            "used_permille": permille_of(used, allowance)
            if allowance else None,
            "overage_mwh": sum(int(row["overage"]) for row in rows),
            "overage_cents": sum(int(row["overage_cents"])
                                 for row in rows),
            "sessions": sum(int(row["sessions"]) for row in rows),
            "schemes": sum(int(row["n"]) for row in schemes),
            "schemes_by_status": grouped_counts(schemes)}
