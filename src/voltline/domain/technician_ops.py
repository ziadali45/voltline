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
from datetime import date

from voltline.domain.common import apply, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.specs_technician import CERTIFICATION_KINDS
from voltline.store import Record, transaction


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


