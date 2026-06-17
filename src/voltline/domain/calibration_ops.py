"""Calibration operations: readings, verdicts and certificates.

A calibration passes only on evidence: readings at a low, a
middle and a high load point, every one inside tolerance. The
error at each point is computed from reference and indicated
energy in basis points, signed, so drift direction survives;
the certificate then runs to the next due date, which is the
performed date plus the calibration interval.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_str,
    as_str,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.store import Record, transaction
from voltline.timeutil import add_months

# Load bands a complete calibration must evidence: a meter can
# be honest at full load and generous at a trickle.
_LOAD_BANDS = (("low", 1, 20), ("middle", 40, 60), ("high", 80, 100))


def schedule_calibration(conn: sqlite3.Connection, *, actor: str,
                         charge_point_id: int, scheduled_on: date,
                         tolerance_bps: int = 200, interval_months: int = 12,
                         technician: str | None = None,
                         reference_standard: str | None = None) -> Record:
    """Schedule a meter calibration for a charge point."""
    refuse_when(not (1 <= tolerance_bps <= 5000),
                f"tolerance {tolerance_bps} bps sits outside 1..5000", code="bad_tolerance",
                error=ValidationError)
    refuse_when(not (1 <= interval_months <= 60),
                f"interval {interval_months} months sits outside 1..60", code="bad_interval",
                error=ValidationError)
    with transaction(conn):
        unit = load(conn, "charge_point", charge_point_id)
        refuse_when(as_str(unit, "status") == "decommissioned",
                    f"charge point {charge_point_id} is decommissioned; its meter needs no"
                    " accuracy", code="unit_decommissioned")
        open_row = conn.execute(
            "SELECT id FROM meter_calibrations WHERE charge_point_id = ?"
            " AND status IN ('scheduled', 'in_progress')", (charge_point_id,)).fetchone()
        if open_row is not None:
            raise StateError(f"calibration {open_row['id']} is already open "
                             f"for charge point {charge_point_id}",
                             code="calibration_open")
        return insert(conn, "meter_calibration", actor,
                      charge_point_id=charge_point_id, status="scheduled",
                      scheduled_on=scheduled_on.isoformat(), tolerance_bps=tolerance_bps,
                      interval_months=interval_months,
                      technician=technician,
                      reference_standard=reference_standard)


def start_calibration(conn: sqlite3.Connection, calibration_id: int, *,
                      actor: str, technician: str | None = None) -> Record:
    """Begin a scheduled calibration, naming who holds the reference."""
    with transaction(conn):
        load_in_status(conn, "meter_calibration", calibration_id, ("scheduled",),
                       f"cannot start meter_calibration {calibration_id} while it is" " {status}"
                       " (allowed: scheduled)", code="invalid_state")
        start_values: dict[str, object] = {"status": "in_progress"}
        if technician is not None:
            start_values["technician"] = require_text(
                technician, "a calibration names its technician",
                code="blank_technician")
        return apply(conn, "meter_calibration", calibration_id, actor, **start_values)


def record_reading(conn: sqlite3.Connection, calibration_id: int, *,
                   actor: str, load_percent: int, reference_mwh: int,
                   indicated_mwh: int) -> Record:
    """Record one load point, computing its signed error in bps."""
    refuse_when(not (1 <= load_percent <= 100), f"load {load_percent}% sits outside 1..100",
                code="bad_load_percent", error=ValidationError)
    refuse_when(reference_mwh <= 0 or indicated_mwh < 0,
                "reference energy must be positive and indicated energy not negative",
                code="bad_reading_energy", error=ValidationError)
    with transaction(conn):
        calibration = load_in_status(conn, "meter_calibration", calibration_id, ("in_progress",),
            f"cannot record readings for meter_calibration {calibration_id} while it"
            " is" " {status} (allowed: in_progress)", code="invalid_state")
        duplicate = conn.execute(
            "SELECT id FROM calibration_readings"
            " WHERE meter_calibration_id = ? AND load_percent = ?",
            (calibration_id, load_percent)).fetchone()
        if duplicate is not None:
            raise StateError(f"load point {load_percent}% already recorded "
                             f"as reading {duplicate['id']}",
                             code="reading_duplicate")
        error_bps = round_ratio((indicated_mwh - reference_mwh) * 10_000,
                                reference_mwh)
        return insert(conn, "calibration_reading", actor,
                      meter_calibration_id=calibration_id,
                      load_percent=load_percent,
                      reference_mwh=reference_mwh,
                      indicated_mwh=indicated_mwh, error_bps=error_bps,
                      within_tolerance=abs(error_bps)
                      <= as_int(calibration, "tolerance_bps"))


def complete_calibration(conn: sqlite3.Connection, calibration_id: int, *,
                         actor: str, performed_on: date) -> Record:
    """Verdict a calibration from its readings across load bands."""
    with transaction(conn):
        calibration = load_in_status(conn, "meter_calibration", calibration_id, ("in_progress",),
            f"cannot complete meter_calibration {calibration_id} while it is" " {status} (allowed:"
            " in_progress)", code="invalid_state")
        readings = conn.execute(
            "SELECT load_percent, error_bps, within_tolerance"
            " FROM calibration_readings WHERE meter_calibration_id = ?"
            " ORDER BY load_percent", (calibration_id,)).fetchall()
        covered = {band for band, low, high in _LOAD_BANDS
                   if any(low <= int(row["load_percent"]) <= high
                          for row in readings)}
        missing = [band for band, _low, _high in _LOAD_BANDS
                   if band not in covered]
        if missing:
            raise StateError(f"calibration {calibration_id} lacks "
                             f"{', '.join(missing)} load evidence; a verdict "
                             "needs all three bands",
                             code="calibration_incomplete")
        worst = max(abs(int(row["error_bps"])) for row in readings)
        passed = all(int(row["within_tolerance"]) for row in readings)
        due = add_months(performed_on,
                         as_int(calibration, "interval_months"))
        verdict = apply(conn, "meter_calibration", calibration_id, actor,
                        status="passed" if passed else "failed",
                        performed_on=performed_on.isoformat(),
                        due_on=due.isoformat() if passed else None,
                        max_error_bps=worst)
        return {"calibration": verdict, "readings": len(readings),
                "max_error_bps": worst,
                "tolerance_bps": as_int(calibration, "tolerance_bps")}


def issue_certificate(conn: sqlite3.Connection, calibration_id: int, *,
                      actor: str, certificate_number: str, issuer: str,
                      issued_on: date) -> Record:
    """Issue the certificate a passed calibration earned."""
    certificate_number = require_text(
        certificate_number, "a certificate carries its number",
        code="blank_certificate_number")
    issuer = require_text(issuer, "a certificate names its issuer",
                          code="blank_issuer")
    with transaction(conn):
        calibration = load_in_status(conn, "meter_calibration", calibration_id, ("passed",),
            f"cannot certify meter_calibration {calibration_id} while it is" " {status} (allowed:"
            " passed)", code="invalid_state")
        existing = conn.execute(
            "SELECT id FROM calibration_certificates"
            " WHERE meter_calibration_id = ? AND status = 'issued'",
            (calibration_id,)).fetchone()
        if existing is not None:
            raise StateError(f"certificate {existing['id']} already covers "
                             f"calibration {calibration_id}",
                             code="certificate_issued")
        due_text = as_opt_str(calibration, "due_on")
        if due_text is None:
            raise StateError(f"passed calibration {calibration_id} has no "
                             "due date to certify to",
                             code="calibration_undated")
        return insert(conn, "calibration_certificate", actor,
                      meter_calibration_id=calibration_id, status="issued",
                      certificate_number=certificate_number,
                      issued_on=issued_on.isoformat(), expires_on=due_text,
                      issuer=issuer)


def revoke_certificate(conn: sqlite3.Connection, certificate_id: int, *,
                       actor: str, reason: str) -> Record:
    """Revoke a certificate, for example after a meter swap."""
    grounds = require_text(reason, "revoking a certificate states why",
                           code="blank_revocation")
    with transaction(conn):
        load_in_status(conn, "calibration_certificate", certificate_id, ("issued",),
                       f"cannot revoke calibration_certificate {certificate_id} while it"
                       " is" " {status} (allowed: issued)", code="invalid_state")
        return apply(conn, "calibration_certificate", certificate_id, actor,
                     status="revoked", revoked_reason=grounds)


def cancel_calibration(conn: sqlite3.Connection, calibration_id: int, *,
                       actor: str, reason: str) -> Record:
    """Cancel a calibration that has not produced a verdict."""
    grounds = require_text(reason, "cancelling a calibration states why",
                           code="blank_cancel_reason")
    with transaction(conn):
        load_in_status(conn, "meter_calibration", calibration_id, ("scheduled", "in_progress"),
                       f"cannot cancel meter_calibration {calibration_id} while it is" " {status}"
                       " (allowed: scheduled, in_progress)", code="invalid_state")
        return apply(conn, "meter_calibration", calibration_id, actor,
                     status="cancelled", cancelled_reason=grounds)


def sweep_calibrations(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark unstarted calibrations missed and certificates expired."""
    with transaction(conn):
        missed = sweep_due(conn, "meter_calibration", actor=actor,
                           date_field="scheduled_on", before=today,
                           from_statuses=("scheduled",), target="missed")
        expired = sweep_due(conn, "calibration_certificate",
                            actor=actor, date_field="expires_on",
                            before=today, from_statuses=("issued",),
                            target="expired")
        return {"today": today.isoformat(), "marked_missed": len(missed),
                "certificates_expired": len(expired)}


def calibration_status(conn: sqlite3.Connection, charge_point_id: int, today: date) -> Record:
    """A unit's calibration compliance: latest verdict and due date."""
    unit = load(conn, "charge_point", charge_point_id)
    history = conn.execute(
        "SELECT status, performed_on, due_on, max_error_bps"
        " FROM meter_calibrations WHERE charge_point_id = ?"
        " AND performed_on IS NOT NULL ORDER BY performed_on DESC, id DESC",
        (charge_point_id,)).fetchall()
    latest_pass = next((row for row in history
                        if row["status"] == "passed"), None)
    open_row = conn.execute(
        "SELECT id, status, scheduled_on FROM meter_calibrations"
        " WHERE charge_point_id = ?" " AND status IN ('scheduled', 'in_progress')"
        " ORDER BY scheduled_on LIMIT 1", (charge_point_id,)).fetchone()
    due_text = str(latest_pass["due_on"]) if latest_pass is not None else None
    days_left = (date.fromisoformat(due_text) - today).days \
        if due_text is not None else None
    return {"charge_point_id": charge_point_id,
            "serial": as_opt_str(unit, "serial"), "today": today.isoformat(),
            "compliant": days_left is not None and days_left >= 0,
            "last_performed_on": (str(history[0]["performed_on"])
                                  if history else None),
            "last_verdict": str(history[0]["status"]) if history else None,
            "due_on": due_text, "days_until_due": days_left,
            "open_calibration_id": (int(open_row["id"])
                                    if open_row is not None else None),
            "drift_history_bps": [int(row["max_error_bps"]) for row in history
                                  if row["max_error_bps"] is not None]}


def calibrations_due(conn: sqlite3.Connection, today: date, *,
                     within_days: int = 60) -> Record:
    """Units whose calibration expires soon or already has."""
    calibration_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT mc.charge_point_id, mc.due_on, mc.max_error_bps, cp.serial,"
        " s.code AS site_code FROM meter_calibrations mc"
        " JOIN charge_points cp ON cp.id = mc.charge_point_id"
        " JOIN sites s ON s.id = cp.site_id" " WHERE mc.status = 'passed' AND mc.due_on <= ?"
        " AND mc.id = (SELECT MAX(id) FROM meter_calibrations"
        "              WHERE charge_point_id = mc.charge_point_id"
        "              AND status = 'passed')"
        " ORDER BY mc.due_on, mc.charge_point_id",
        (calibration_horizon.isoformat(),)).fetchall()
    due = [{"charge_point_id": int(row["charge_point_id"]),
            "serial": row["serial"], "site_code": row["site_code"], "due_on": str(row["due_on"]),
            "days_until_due": (date.fromisoformat(str(row["due_on"]))
                               - today).days,
            "max_error_bps": int(row["max_error_bps"])} for row in rows]
    return {**horizon_window(today, within_days), "due": due, "due_count": len(due),
            "already_overdue": sum(1 for entry in due
                                   if entry["days_until_due"] < 0)}


def calibration_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Calibration verdicts and error burden for a period."""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n," " COALESCE(SUM(max_error_bps), 0) AS error_sum,"
        " COUNT(max_error_bps) AS error_count,"
        " MAX(max_error_bps) AS worst FROM meter_calibrations"
        " WHERE performed_on >= ? AND performed_on <= ?"
        " GROUP BY status", (start.isoformat(), end.isoformat())).fetchall()
    certificates = grouped_rows(conn, "calibration_certificate", "status", date_field="issued_on",
                                period=(start.isoformat(), end.isoformat()))
    verdicts = [row for row in rows
                if row["status"] in ("passed", "failed")]
    verdict_count = rows_total(verdicts)
    error_count = sum(int(row["error_count"]) for row in verdicts)
    return {"period": checked_period(start, end),
            "calibrations": rows_total(rows),
            "by_status": grouped_counts(rows),
            "pass_permille": permille_of( sum(int(row["n"]) for row in verdicts
                    if row["status"] == "passed"), verdict_count),
            "average_max_error_bps": (
                sum(int(row["error_sum"]) for row in verdicts)
                // error_count if error_count else None),
            "worst_error_bps": max(
                (int(row["worst"]) for row in verdicts
                 if row["worst"] is not None), default=None),
            "certificates_issued": sum(int(row["n"])
                                       for row in certificates),
            "certificates_by_status": grouped_counts(certificates)}
