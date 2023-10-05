"""Fault analysis: severity and source mix, density, repair bands.

Read models over reported faults. Open means open, acknowledged or
in progress; resolved and closed are history. Repair minutes are
whole minutes from report to resolution, rounded in SQL so float
julianday arithmetic cannot shave a minute off.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def severity_mix(conn: sqlite3.Connection, severity_start: date, severity_end: date) -> Record:
    """Faults by severity in the period, open share per severity.

    Every severity appears even at zero so a clean month for
    critical faults reads as zero, not as a missing row.
    """
    severity_window = period_bounds(severity_start, severity_end)
    rows = conn.execute(
        "SELECT fm.severity AS severity, COUNT(*) AS faults,"
        " COALESCE(SUM(fm.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults,"
        " COALESCE(SUM(fm.status IN ('resolved', 'closed')), 0) AS resolved,"
        " COUNT(DISTINCT fm.charge_point_id) AS charge_points,"
        " COALESCE(SUM(CAST(ROUND((julianday(fm.resolved_at)"
        " - julianday(fm.reported_at)) * 1440) AS INTEGER)), 0)"
        " AS repair_minutes_total"
        " FROM faults fm WHERE fm.reported_at >= ? AND fm.reported_at < ?"
        " GROUP BY fm.severity", severity_window).fetchall()
    found = {str(r["severity"]): dict(r) for r in rows}
    total_faults = sum(as_int(r, "faults") for r in found.values())
    severity_rows: list[Record] = []
    for label in ("critical", "high", "medium", "low"):
        cell = found.get(label, {"faults": 0, "open_faults": 0, "resolved": 0,
                                 "charge_points": 0, "repair_minutes_total": 0})
        severity_rows.append({
            "severity": label, "faults": as_int(cell, "faults"),
            "open_faults": as_int(cell, "open_faults"),
            "resolved": as_int(cell, "resolved"),
            "charge_points": as_int(cell, "charge_points"),
            "share_permille": permille_of(as_int(cell, "faults"), total_faults),
            "open_share_permille": permille_of(
                as_int(cell, "open_faults"), as_int(cell, "faults")),
            "average_repair_milli_minutes": average_milli(
                as_int(cell, "repair_minutes_total"),
                as_int(cell, "resolved")) if cell["resolved"] else 0})
    return {
        "period": period_pair(severity_start, severity_end), "severities": severity_rows,
        "faults": total_faults,
        "open_faults": sum(as_int(r, "open_faults") for r in severity_rows),
        "blocking_open": sum(as_int(r, "open_faults") for r in severity_rows[:2]),
    }
