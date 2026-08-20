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

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_technician import CERTIFICATION_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment


def register_technician(
    conn: sqlite3.Connection,
    *,
    actor: str,
    name: str,
    employee_code: str,
    base_site_id: int | None = None,
    phone: str | None = None,
    joined_on: date | None = None,
) -> Record:
    """Register a field technician with a unique employee code."""
    name = require_text(name, "a technician needs their name", code="blank_name")
    employee_code = require_text(
        employee_code, "a technician needs an employee code", code="blank_employee_code"
    )
    with transaction(conn):
        if base_site_id is not None:
            load(conn, "site", base_site_id)
        refuse_if_exists(
            conn,
            "SELECT id FROM technicians WHERE employee_code = ?",
            (employee_code,),
            f"employee code {employee_code} already belongs to technician {{id}}",
            code="employee_code_taken",
        )
        return insert(
            conn,
            "technician",
            actor,
            site_id=base_site_id,
            name=name,
            employee_code=employee_code,
            status="active",
            phone=phone,
            joined_on=joined_on.isoformat() if joined_on else None,
        )


def set_technician_status(
    conn: sqlite3.Connection, technician_id: int, *, actor: str, status: str
) -> Record:
    """Move a technician between active, on leave and left.

    Leaving with future shifts still rostered refuses: those
    shifts need a named replacement first, or the roster lies
    about coverage it will not have.
    """
    if status not in ("active", "on_leave", "left"):
        raise ValidationError(
            f"technician status must be active, on_leave or left, not {status!r}",
            code="bad_technician_status",
        )
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        if as_str(technician, "status") == status:
            raise StateError(
                f"technician {technician_id} is already {status}",
                code="technician_status_unchanged",
            )
        if status == "left":
            future = conn.execute(
                "SELECT COUNT(*) AS n FROM shift_assignments"
                " WHERE technician_id = ? AND status = 'scheduled'",
                (technician_id,),
            ).fetchone()
            if int(future["n"]):
                raise StateError(
                    f"technician {technician_id} still has {future['n']} "
                    "scheduled shift(s); reassign or cancel them first",
                    code="technician_has_shifts",
                )
        return apply(conn, "technician", technician_id, actor, status=status)


def add_certification(
    conn: sqlite3.Connection,
    technician_id: int,
    *,
    actor: str,
    kind: str,
    issued_on: date,
    expires_on: date,
    issuer: str,
    certificate_reference: str,
) -> Record:
    """Record a certification, refusing a second valid one of its kind."""
    issuer = require_text(issuer, "a certification needs its issuer", code="blank_issuer")
    certificate_reference = require_text(
        certificate_reference,
        "a certification needs its certificate reference",
        code="blank_certificate_reference",
    )
    if kind not in CERTIFICATION_KINDS:
        raise ValidationError(f"unknown certification kind {kind!r}", code="bad_certification_kind")
    if expires_on <= issued_on:
        raise ValidationError(
            f"certification expires {expires_on} no later than it was issued {issued_on}",
            code="bad_certification_term",
        )
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        if as_str(technician, "status") == "left":
            raise StateError(
                f"technician {technician_id} has left; new "
                "certifications belong to their next employer",
                code="technician_left",
            )
        overlap = conn.execute(
            "SELECT id, expires_on FROM technician_certifications"
            " WHERE technician_id = ? AND kind = ? AND status = 'valid'"
            " AND issued_on <= ? AND expires_on >= ?",
            (technician_id, kind, expires_on.isoformat(), issued_on.isoformat()),
        ).fetchone()
        if overlap is not None:
            raise StateError(
                f"technician {technician_id} already holds valid {kind} "
                f"certification {overlap['id']} to {overlap['expires_on']}; "
                "a renewal starts after it ends or replaces it by revocation",
                code="certification_overlap",
            )
        return insert(
            conn,
            "technician_certification",
            actor,
            technician_id=technician_id,
            kind=kind,
            status="valid",
            issued_on=issued_on.isoformat(),
            expires_on=expires_on.isoformat(),
            issuer=issuer,
            certificate_reference=certificate_reference,
        )


def revoke_certification(
    conn: sqlite3.Connection, certification_id: int, *, actor: str, reason: str
) -> Record:
    """Revoke a certification with its grounds; future shifts re-check."""
    reason = require_text(
        reason, "revoking a certification needs its grounds", code="blank_revocation"
    )
    with transaction(conn):
        certification = load(conn, "technician_certification", certification_id)
        if as_str(certification, "status") != "valid":
            raise StateError(
                f"certification {certification_id} is {certification['status']}, not valid",
                code="certification_not_valid",
            )
        return apply(
            conn,
            "technician_certification",
            certification_id,
            actor,
            status="revoked",
            revoked_reason=reason,
        )


def _certified_for(
    conn: sqlite3.Connection, technician_id: int, kind: str, starts: datetime, ends: datetime
) -> bool:
    row = conn.execute(
        "SELECT id FROM technician_certifications WHERE technician_id = ?"
        " AND kind = ? AND status = 'valid' AND issued_on <= ?"
        " AND expires_on >= ?",
        (technician_id, kind, starts.date().isoformat(), ends.date().isoformat()),
    ).fetchone()
    return row is not None


def schedule_shift(
    conn: sqlite3.Connection,
    *,
    actor: str,
    technician_id: int,
    site_id: int,
    role: str,
    starts_at: datetime,
    ends_at: datetime,
    required_certification: str | None = None,
    notes: str | None = None,
) -> Record:
    """Roster a technician, checking overlap, status and certification."""
    if role not in ("lead", "technician", "apprentice"):
        raise ValidationError(
            f"shift role must be lead, technician or apprentice, not {role!r}",
            code="bad_shift_role",
        )
    if ends_at <= starts_at:
        raise ValidationError("a shift ends no later than it starts", code="bad_shift_window")
    if (ends_at - starts_at) > timedelta(hours=16):
        raise ValidationError(
            "a shift longer than sixteen hours is a roster error, not dedication",
            code="shift_too_long",
        )
    if required_certification is not None and required_certification not in CERTIFICATION_KINDS:
        raise ValidationError(
            f"unknown required certification {required_certification!r}",
            code="bad_certification_kind",
        )
    with transaction(conn):
        technician = load(conn, "technician", technician_id)
        shift_site = load(conn, "site", site_id)
        if as_str(technician, "status") != "active":
            raise StateError(
                f"technician {technician_id} is {technician['status']} and cannot be rostered",
                code="technician_not_active",
            )
        overlap = conn.execute(
            "SELECT id, starts_at, ends_at FROM shift_assignments"
            " WHERE technician_id = ? AND status = 'scheduled'"
            " AND starts_at < ? AND ends_at > ?",
            (technician_id, format_ts(ends_at), format_ts(starts_at)),
        ).fetchone()
        if overlap is not None:
            raise StateError(
                f"technician {technician_id} already works shift "
                f"{overlap['id']} {overlap['starts_at']}..{overlap['ends_at']}",
                code="shift_overlap",
            )
        if required_certification is not None and not _certified_for(
            conn, technician_id, required_certification, starts_at, ends_at
        ):
            raise StateError(
                f"technician {technician_id} holds no valid "
                f"{required_certification} certification covering "
                f"{starts_at.date()}..{ends_at.date()}",
                code="certification_missing",
            )
        return insert(
            conn,
            "shift_assignment",
            actor,
            technician_id=technician_id,
            site_id=as_int(shift_site, "id"),
            role=role,
            status="scheduled",
            starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at),
            required_certification=required_certification,
            notes=notes,
        )


def _close_shift(
    conn: sqlite3.Connection, shift_id: int, actor: str, target: str, at: datetime | None
) -> Record:
    moment = resolve_moment(at)
    with transaction(conn):
        shift = load(conn, "shift_assignment", shift_id)
        if as_str(shift, "status") != "scheduled":
            raise StateError(
                f"shift {shift_id} is {shift['status']}; only a scheduled shift closes",
                code="shift_not_scheduled",
            )
        if target == "completed" and moment < parse_ts(as_str(shift, "starts_at")):
            raise ValidationError(
                "a shift cannot complete before it starts", code="complete_before_start"
            )
        shift_values: dict[str, object] = {"status": target}
        if target == "completed":
            shift_values["completed_at"] = format_ts(moment)
        return apply(conn, "shift_assignment", shift_id, actor, **shift_values)


def complete_shift(
    conn: sqlite3.Connection, shift_id: int, *, actor: str, at: datetime | None = None
) -> Record:
    """Mark a scheduled shift worked."""
    return _close_shift(conn, shift_id, actor, "completed", at)


def cancel_shift(conn: sqlite3.Connection, shift_id: int, *, actor: str) -> Record:
    """Cancel a scheduled shift, freeing the technician's window."""
    return _close_shift(conn, shift_id, actor, "cancelled", None)


def mark_no_show(conn: sqlite3.Connection, shift_id: int, *, actor: str) -> Record:
    """Record a rostered technician not turning up."""
    return _close_shift(conn, shift_id, actor, "no_show", None)


def expiring_certifications(
    conn: sqlite3.Connection, today: date, *, within_days: int = 60
) -> Record:
    """Valid certifications expiring soon, with shifts they endanger."""
    certification_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT tc.id, tc.technician_id, tc.kind, tc.expires_on, t.name"
        " FROM technician_certifications tc"
        " JOIN technicians t ON t.id = tc.technician_id"
        " WHERE tc.status = 'valid' AND tc.expires_on >= ? AND tc.expires_on <= ?"
        " ORDER BY tc.expires_on, tc.id",
        (today.isoformat(), certification_horizon.isoformat()),
    ).fetchall()
    expiring: list[Record] = []
    for row in rows:
        endangered = conn.execute(
            "SELECT COUNT(*) AS n FROM shift_assignments"
            " WHERE technician_id = ? AND required_certification = ?"
            " AND status = 'scheduled' AND substr(ends_at, 1, 10) > ?",
            (int(row["technician_id"]), str(row["kind"]), str(row["expires_on"])),
        ).fetchone()
        expiring.append(
            {
                "certification_id": int(row["id"]),
                "technician_id": int(row["technician_id"]),
                "technician_name": str(row["name"]),
                "kind": str(row["kind"]),
                "expires_on": str(row["expires_on"]),
                "days_left": (date.fromisoformat(str(row["expires_on"])) - today).days,
                "shifts_beyond_expiry": int(endangered["n"]),
            }
        )
    return {
        **horizon_window(today, within_days),
        "certifications": expiring,
        "expiring_count": len(expiring),
    }


def site_roster(conn: sqlite3.Connection, site_id: int, start: date, end: date) -> Record:
    """Who is rostered at a site across a window, with lead coverage."""
    rostered_site = load(conn, "site", site_id)
    rows = conn.execute(
        "SELECT sa.id, sa.technician_id, t.name, sa.role, sa.status,"
        " sa.starts_at, sa.ends_at, sa.required_certification"
        " FROM shift_assignments sa JOIN technicians t ON t.id = sa.technician_id"
        " WHERE sa.site_id = ? AND substr(sa.starts_at, 1, 10) >= ?"
        " AND substr(sa.starts_at, 1, 10) <= ?"
        " AND sa.status != 'cancelled' ORDER BY sa.starts_at, sa.id",
        (site_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    shifts: list[Record] = [
        {
            "shift_id": int(row["id"]),
            "technician_id": int(row["technician_id"]),
            "technician_name": str(row["name"]),
            "role": str(row["role"]),
            "status": str(row["status"]),
            "starts_at": str(row["starts_at"]),
            "ends_at": str(row["ends_at"]),
            "required_certification": row["required_certification"],
        }
        for row in rows
    ]
    lead_days = {
        str(row["starts_at"])[:10]
        for row in rows
        if row["role"] == "lead" and row["status"] != "no_show"
    }
    window_days = (end - start).days + 1
    return {
        "site_id": site_id,
        "site_code": as_str(rostered_site, "code"),
        "window": checked_period(start, end),
        "shifts": shifts,
        "shift_count": len(shifts),
        "days_with_lead": len(lead_days),
        "window_days": window_days,
        "lead_coverage_permille": permille_of(len(lead_days), window_days),
    }


def technician_summary(conn: sqlite3.Connection, technician_id: int, today: date) -> Record:
    """One technician: certifications held, shift record, next shift."""
    technician = load(conn, "technician", technician_id)
    certifications = conn.execute(
        "SELECT id, kind, status, issued_on, expires_on FROM"
        " technician_certifications WHERE technician_id = ?"
        " ORDER BY kind, expires_on",
        (technician_id,),
    ).fetchall()
    shifts = conn.execute(
        "SELECT status, COUNT(*) AS n FROM shift_assignments"
        " WHERE technician_id = ? GROUP BY status",
        (technician_id,),
    ).fetchall()
    next_shift = conn.execute(
        "SELECT id, site_id, role, starts_at FROM shift_assignments"
        " WHERE technician_id = ? AND status = 'scheduled'"
        " AND substr(starts_at, 1, 10) >= ? ORDER BY starts_at LIMIT 1",
        (technician_id, today.isoformat()),
    ).fetchone()
    by_status = {str(row["status"]): int(row["n"]) for row in shifts}
    decided = by_status.get("completed", 0) + by_status.get("no_show", 0)
    return {
        "technician": technician,
        "certifications": [
            {
                "certification_id": int(row["id"]),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "issued_on": str(row["issued_on"]),
                "expires_on": str(row["expires_on"]),
                "covers_today": row["status"] == "valid"
                and str(row["issued_on"]) <= today.isoformat() <= str(row["expires_on"]),
            }
            for row in certifications
        ],
        "shifts_by_status": by_status,
        "attendance_permille": permille_of(by_status.get("completed", 0), decided)
        if decided
        else None,
        "next_shift": (
            {
                "shift_id": int(next_shift["id"]),
                "site_id": int(next_shift["site_id"]),
                "role": str(next_shift["role"]),
                "starts_at": str(next_shift["starts_at"]),
            }
            if next_shift is not None
            else None
        ),
    }


def coverage_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Roster health across sites: lead gaps, no-shows, role mix."""
    rows = conn.execute(
        "SELECT sa.site_id, s.code AS site_code, sa.role, sa.status,"
        " substr(sa.starts_at, 1, 10) AS shift_day FROM shift_assignments sa"
        " JOIN sites s ON s.id = sa.site_id"
        " WHERE substr(sa.starts_at, 1, 10) >= ?"
        " AND substr(sa.starts_at, 1, 10) <= ? AND sa.status != 'cancelled'",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    by_role = count_by(row["role"] for row in rows)
    by_status = count_by(row["status"] for row in rows)
    site_days: dict[str, set[str]] = {}
    lead_days: dict[str, set[str]] = {}
    for row in rows:
        code = str(row["site_code"])
        site_days.setdefault(code, set()).add(str(row["shift_day"]))
        if row["role"] == "lead" and row["status"] != "no_show":
            lead_days.setdefault(code, set()).add(str(row["shift_day"]))
    gaps = {
        code: sorted(days - lead_days.get(code, set())) for code, days in sorted(site_days.items())
    }
    decided = by_status.get("completed", 0) + by_status.get("no_show", 0)
    return {
        "period": checked_period(start, end),
        "shifts": len(rows),
        "by_role": by_role,
        "by_status": by_status,
        "site_days_rostered": sum(len(days) for days in site_days.values()),
        "site_days_without_lead": sum(len(days) for days in gaps.values()),
        "lead_gaps_by_site": {code: days for code, days in gaps.items() if days},
        "attendance_permille": permille_of(by_status.get("completed", 0), decided)
        if decided
        else None,
    }
