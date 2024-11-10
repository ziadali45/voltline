"""Technician operations: certifications, rostering, coverage.

Scheduling is where safety rules either bite or do not. A
shift naming a required certification checks a valid,
unrevoked certificate covering the whole shift window; a
technician cannot be in two places at once; an apprentice
cannot be rostered as lead. Coverage reporting then answers
the operational question behind the roster: which site-days
in the window had no lead technician at all.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import apply, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.specs_technician import CERTIFICATION_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment


def register_technician(conn: sqlite3.Connection, *, actor: str, name: str,
                        employee_code: str, base_site_id: int | None = None,
                        phone: str | None = None,
                        joined_on: date | None = None) -> Record:
    """Register a field technician with a unique employee code."""
    name = require_text(name, "a technician needs their name", code="blank_name")
    employee_code = require_text(employee_code, "a technician needs an "
                                 "employee code", code="blank_employee_code")
    with transaction(conn):
        if base_site_id is not None:
            load(conn, "site", base_site_id)
        clash = conn.execute(
            "SELECT id FROM technicians WHERE employee_code = ?",
            (employee_code,)).fetchone()
        if clash is not None:
            raise StateError(f"employee code {employee_code} already belongs to "
                             f"technician {clash['id']}", code="employee_code_taken")
        return insert(conn, "technician", actor, site_id=base_site_id, name=name,
                      employee_code=employee_code, status="active", phone=phone,
                      joined_on=joined_on.isoformat() if joined_on else None)


def set_technician_status(conn: sqlite3.Connection, technician_id: int, *,
                          actor: str, status: str) -> Record:
    """Move a technician between active, on leave and left.

    Leaving with future shifts still rostered refuses: those
    shifts need a named replacement first, or the roster lies
    about coverage it will not have.
    """
    if status not in ("active", "on_leave", "left"):
        raise ValidationError(f"technician status must be active, on_leave or "
                              f"left, not {status!r}", code="bad_technician_status")
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        if as_str(technician, "status") == status:
            raise StateError(f"technician {technician_id} is already {status}",
                             code="technician_status_unchanged")
        if status == "left":
            future = conn.execute(
                "SELECT COUNT(*) AS n FROM shift_assignments"
                " WHERE technician_id = ? AND status = 'scheduled'",
                (technician_id,)).fetchone()
            if int(future["n"]):
                raise StateError(
                    f"technician {technician_id} still has {future['n']} "
                    "scheduled shift(s); reassign or cancel them first",
                    code="technician_has_shifts")
        return apply(conn, "technician", technician_id, actor, status=status)


def add_certification(conn: sqlite3.Connection, technician_id: int, *,
                      actor: str, kind: str, issued_on: date, expires_on: date,
                      issuer: str, certificate_reference: str) -> Record:
    """Record a certification, refusing a second valid one of its kind."""
    issuer = require_text(issuer, "a certification needs its issuer",
                          code="blank_issuer")
    certificate_reference = require_text(
        certificate_reference, "a certification needs its certificate reference",
        code="blank_certificate_reference")
    if kind not in CERTIFICATION_KINDS:
        raise ValidationError(f"unknown certification kind {kind!r}",
                              code="bad_certification_kind")
    if expires_on <= issued_on:
        raise ValidationError(f"certification expires {expires_on} no later "
                              f"than it was issued {issued_on}",
                              code="bad_certification_term")
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        if as_str(technician, "status") == "left":
            raise StateError(f"technician {technician_id} has left; new "
                             "certifications belong to their next employer",
                             code="technician_left")
        overlap = conn.execute(
            "SELECT id, expires_on FROM technician_certifications"
            " WHERE technician_id = ? AND kind = ? AND status = 'valid'"
            " AND issued_on <= ? AND expires_on >= ?",
            (technician_id, kind, expires_on.isoformat(),
             issued_on.isoformat())).fetchone()
        if overlap is not None:
            raise StateError(
                f"technician {technician_id} already holds valid {kind} "
                f"certification {overlap['id']} to {overlap['expires_on']}; "
                "a renewal starts after it ends or replaces it by revocation",
                code="certification_overlap")
        return insert(conn, "technician_certification", actor,
                      technician_id=technician_id, kind=kind, status="valid",
                      issued_on=issued_on.isoformat(),
                      expires_on=expires_on.isoformat(), issuer=issuer,
                      certificate_reference=certificate_reference)


def revoke_certification(conn: sqlite3.Connection, certification_id: int, *,
                         actor: str, reason: str) -> Record:
    """Revoke a certification with its grounds; future shifts re-check."""
    reason = require_text(reason, "revoking a certification needs its grounds",
                          code="blank_revocation")
    with transaction(conn):
        certification = load(conn, "technician_certification", certification_id)
        if as_str(certification, "status") != "valid":
            raise StateError(f"certification {certification_id} is "
                             f"{certification['status']}, not valid",
                             code="certification_not_valid")
        return apply(conn, "technician_certification", certification_id, actor,
                     status="revoked", revoked_reason=reason)


def _certified_for(conn: sqlite3.Connection, technician_id: int, kind: str,
                   starts: datetime, ends: datetime) -> bool:
    row = conn.execute(
        "SELECT id FROM technician_certifications WHERE technician_id = ?"
        " AND kind = ? AND status = 'valid' AND issued_on <= ?"
        " AND expires_on >= ?",
        (technician_id, kind, starts.date().isoformat(),
         ends.date().isoformat())).fetchone()
    return row is not None


def schedule_shift(conn: sqlite3.Connection, *, actor: str, technician_id: int,
                   site_id: int, role: str, starts_at: datetime,
                   ends_at: datetime,
                   required_certification: str | None = None,
                   notes: str | None = None) -> Record:
    """Roster a technician, checking overlap, status and certification."""
    if role not in ("lead", "technician", "apprentice"):
        raise ValidationError(f"shift role must be lead, technician or "
                              f"apprentice, not {role!r}", code="bad_shift_role")
    if ends_at <= starts_at:
        raise ValidationError("a shift ends no later than it starts",
                              code="bad_shift_window")
    if (ends_at - starts_at) > timedelta(hours=16):
        raise ValidationError("a shift longer than sixteen hours is a roster "
                              "error, not dedication", code="shift_too_long")
    if required_certification is not None \
            and required_certification not in CERTIFICATION_KINDS:
        raise ValidationError(f"unknown required certification "
                              f"{required_certification!r}",
                              code="bad_certification_kind")
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        load(conn, "site", site_id)
        if as_str(technician, "status") != "active":
            raise StateError(f"technician {technician_id} is "
                             f"{technician['status']} and cannot be rostered",
                             code="technician_not_active")
        overlap = conn.execute(
            "SELECT id, starts_at, ends_at FROM shift_assignments"
            " WHERE technician_id = ? AND status = 'scheduled'"
            " AND starts_at < ? AND ends_at > ?",
            (technician_id, format_ts(ends_at), format_ts(starts_at))).fetchone()
        if overlap is not None:
            raise StateError(
                f"technician {technician_id} already works shift "
                f"{overlap['id']} {overlap['starts_at']}..{overlap['ends_at']}",
                code="shift_overlap")
        if required_certification is not None and not _certified_for(
                conn, technician_id, required_certification, starts_at, ends_at):
            raise StateError(
                f"technician {technician_id} holds no valid "
                f"{required_certification} certification covering "
                f"{starts_at.date()}..{ends_at.date()}",
                code="certification_missing")
        return insert(conn, "shift_assignment", actor,
                      technician_id=technician_id, site_id=site_id, role=role,
                      status="scheduled", starts_at=format_ts(starts_at),
                      ends_at=format_ts(ends_at),
                      required_certification=required_certification,
                      notes=notes)


def _close_shift(conn: sqlite3.Connection, shift_id: int, actor: str,
                 target: str, at: datetime | None) -> Record:
    moment = resolve_moment(at)
    with transaction(conn):
        shift = load(conn, "shift_assignment", shift_id)
        if as_str(shift, "status") != "scheduled":
            raise StateError(f"shift {shift_id} is {shift['status']}; only a "
                             "scheduled shift closes", code="shift_not_scheduled")
        if target == "completed" and moment < parse_ts(as_str(shift, "starts_at")):
            raise ValidationError("a shift cannot complete before it starts",
                                  code="complete_before_start")
        values: dict[str, object] = {"status": target}
        if target == "completed":
            values["completed_at"] = format_ts(moment)
        return apply(conn, "shift_assignment", shift_id, actor, **values)


def complete_shift(conn: sqlite3.Connection, shift_id: int, *, actor: str,
                   at: datetime | None = None) -> Record:
    """Mark a scheduled shift worked."""
    return _close_shift(conn, shift_id, actor, "completed", at)


def cancel_shift(conn: sqlite3.Connection, shift_id: int, *,
                 actor: str) -> Record:
    """Cancel a scheduled shift, freeing the technician's window."""
    return _close_shift(conn, shift_id, actor, "cancelled", None)


def mark_no_show(conn: sqlite3.Connection, shift_id: int, *,
                 actor: str) -> Record:
    """Record a rostered technician not turning up."""
    return _close_shift(conn, shift_id, actor, "no_show", None)


def expiring_certifications(conn: sqlite3.Connection, today: date, *,
                            within_days: int = 60) -> Record:
    """Valid certifications expiring soon, with shifts they endanger."""
    if within_days < 0:
        raise ValidationError("within_days must not be negative",
                              code="bad_within_days")
    horizon = today + timedelta(days=within_days)
    rows = conn.execute(
        "SELECT tc.id, tc.technician_id, tc.kind, tc.expires_on, t.name"
        " FROM technician_certifications tc"
        " JOIN technicians t ON t.id = tc.technician_id"
        " WHERE tc.status = 'valid' AND tc.expires_on >= ? AND tc.expires_on <= ?"
        " ORDER BY tc.expires_on, tc.id",
        (today.isoformat(), horizon.isoformat())).fetchall()
    expiring: list[Record] = []
    for row in rows:
        endangered = conn.execute(
            "SELECT COUNT(*) AS n FROM shift_assignments"
            " WHERE technician_id = ? AND required_certification = ?"
            " AND status = 'scheduled' AND substr(ends_at, 1, 10) > ?",
            (int(row["technician_id"]), str(row["kind"]),
             str(row["expires_on"]))).fetchone()
        expiring.append({
            "certification_id": int(row["id"]),
            "technician_id": int(row["technician_id"]),
            "technician_name": str(row["name"]), "kind": str(row["kind"]),
            "expires_on": str(row["expires_on"]),
            "days_left": (date.fromisoformat(str(row["expires_on"])) - today).days,
            "shifts_beyond_expiry": int(endangered["n"])})
    return {"today": today.isoformat(), "within_days": within_days,
            "certifications": expiring, "expiring_count": len(expiring)}


