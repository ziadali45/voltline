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
    as_str,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

# Load bands a complete calibration must evidence: a meter can
# be honest at full load and generous at a trickle.
_LOAD_BANDS = (("low", 1, 20), ("middle", 40, 60), ("high", 80, 100))


def schedule_calibration(conn: sqlite3.Connection, *, actor: str,
                         charge_point_id: int, scheduled_on: date,
                         tolerance_bps: int = 200, interval_months: int = 12,
                         technician: str | None = None,
                         reference_standard: str | None = None) -> Record:
    """Schedule a meter calibration for a charge point."""
    if not 1 <= tolerance_bps <= 5000:
        raise ValidationError(f"tolerance {tolerance_bps} bps sits outside "
                              "1..5000", code="bad_tolerance")
    if not 1 <= interval_months <= 60:
        raise ValidationError(f"interval {interval_months} months sits "
                              "outside 1..60", code="bad_interval")
    with transaction(conn):
        unit = load(conn, "charge_point", charge_point_id)
        if as_str(unit, "status") == "decommissioned":
            raise StateError(f"charge point {charge_point_id} is "
                             "decommissioned; its meter needs no accuracy",
                             code="unit_decommissioned")
        open_row = conn.execute(
            "SELECT id FROM meter_calibrations WHERE charge_point_id = ?"
            " AND status IN ('scheduled', 'in_progress')",
            (charge_point_id,)).fetchone()
        if open_row is not None:
            raise StateError(f"calibration {open_row['id']} is already open "
                             f"for charge point {charge_point_id}",
                             code="calibration_open")
        return insert(conn, "meter_calibration", actor,
                      charge_point_id=charge_point_id, status="scheduled",
                      scheduled_on=scheduled_on.isoformat(),
                      tolerance_bps=tolerance_bps,
                      interval_months=interval_months,
                      technician=technician,
                      reference_standard=reference_standard)


def start_calibration(conn: sqlite3.Connection, calibration_id: int, *,
                      actor: str, technician: str | None = None) -> Record:
    """Begin a scheduled calibration, naming who holds the reference."""
    with transaction(conn):
        calibration = load(conn, "meter_calibration", calibration_id)
        require_status(calibration, "meter_calibration", ("scheduled",),
                       "start")
        values: dict[str, object] = {"status": "in_progress"}
        if technician is not None:
            values["technician"] = require_text(
                technician, "a calibration names its technician",
                code="blank_technician")
        return apply(conn, "meter_calibration", calibration_id, actor,
                     **values)

