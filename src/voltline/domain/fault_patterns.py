"""Fault patterns: hour and weekday shape of reports."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.store import Record
from voltline.timeutil import period_bounds


def hour_profile(conn: sqlite3.Connection, fhour_start: date,
                 fhour_end: date) -> Record:
    """Fault reports by hour of day, quiet hours kept at zero.

    A fault spike at shift change reads differently from one at
    peak charging; severe and still-open counts ride along so the
    peak hour is judged by weight, not just volume.
    """
    fhour_bounds = period_bounds(fhour_start, fhour_end)
    fhour_source = conn.execute(
        "SELECT CAST(strftime('%H', fh.reported_at) AS INTEGER) AS reported_hour,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(fh.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fh.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults, COUNT(DISTINCT fh.charge_point_id) AS charge_points"
        " FROM faults fh WHERE fh.reported_at >= ? AND fh.reported_at < ?"
        " GROUP BY reported_hour", fhour_bounds).fetchall()
    fhour_found = {int(r["reported_hour"]): r for r in fhour_source}
    fhour_total = sum(int(r["faults"]) for r in fhour_source)
    fhour_rows: list[Record] = []
    for fhour_label in range(24):
        fhour_row = fhour_found.get(fhour_label)
        if fhour_row is None:
            fhour_rows.append({
                "reported_hour": fhour_label, "faults": 0, "severe": 0,
                "open_faults": 0, "charge_points": 0, "share_permille": 0,
                "severe_permille": 0})
        else:
            fhour_entry = typed_row(
                fhour_row, ints=("reported_hour", "faults", "severe",
                                 "open_faults", "charge_points"))
            fhour_faults = as_int(fhour_entry, "faults")
            fhour_entry["share_permille"] = permille_of(fhour_faults, fhour_total)
            fhour_entry["severe_permille"] = permille_of(
                as_int(fhour_entry, "severe"), fhour_faults)
            fhour_rows.append(fhour_entry)
    fhour_peak = max(fhour_rows, key=lambda r: as_int(r, "faults"))
    return {
        "period": period_pair(fhour_start, fhour_end), "hours": fhour_rows,
        "faults": fhour_total, "peak_hour": fhour_peak["reported_hour"],
        "active_hours": sum(1 for r in fhour_rows if as_int(r, "faults")),
        **common.totals_of(fhour_rows, ("severe", "open_faults")),
    }


def weekday_profile(conn: sqlite3.Connection, fday_start: date,
                    fday_end: date) -> Record:
    """Fault reports by weekday, severe and open weight beside volume.

    Monday-morning fault discovery after a quiet weekend is a
    monitoring gap, not a reliability cliff; the weekday shape
    separates discovery patterns from failure patterns.
    """
    fday_bounds = period_bounds(fday_start, fday_end)
    fday_source = conn.execute(
        "SELECT CAST(strftime('%w', fw.reported_at) AS INTEGER) AS weekday, COUNT(*) AS faults,"
        " COALESCE(SUM(fw.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fw.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults, COUNT(DISTINCT fw.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT fw.code) AS codes"
        " FROM faults fw WHERE fw.reported_at >= ? AND fw.reported_at < ?"
        " GROUP BY weekday", fday_bounds).fetchall()
    fday_found = {int(r["weekday"]): r for r in fday_source}
    fday_total = sum(int(r["faults"]) for r in fday_source)
    fday_rows: list[Record] = []
    for fday_number, fday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"),
                                    (6, "saturday"), (0, "sunday")):
        fday_row = fday_found.get(fday_number)
        if fday_row is None:
            fday_rows.append({
                "weekday": fday_label, "faults": 0, "severe": 0,
                "open_faults": 0, "charge_points": 0, "codes": 0,
                "share_permille": 0, "severe_permille": 0})
        else:
            fday_entry = typed_row(
                fday_row, ints=("faults", "severe", "open_faults",
                                "charge_points", "codes"))
            fday_faults = as_int(fday_entry, "faults")
            fday_entry["weekday"] = fday_label
            fday_entry["share_permille"] = permille_of(fday_faults, fday_total)
            fday_entry["severe_permille"] = permille_of(
                as_int(fday_entry, "severe"), fday_faults)
            fday_rows.append(fday_entry)
    fday_busiest = max(fday_rows, key=lambda r: as_int(r, "faults"))
    return {
        "period": period_pair(fday_start, fday_end), "weekdays": fday_rows,
        "faults": fday_total, "busiest_weekday": fday_busiest["weekday"],
        "weekend_faults": as_int(fday_rows[5], "faults")
        + as_int(fday_rows[6], "faults"),
        **common.totals_of(fday_rows, ("severe", "open_faults")),
    }
