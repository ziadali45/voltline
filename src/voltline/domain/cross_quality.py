"""Cross-quality reports: service outcomes joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_source_matrix(conn: sqlite3.Connection,
                                 sevsrc_start: date, sevsrc_end: date) -> Record:
    """Faults by severity with reporting source split in a period.

    Severity without source cannot tell a telemetry alarm from a
    driver complaint about the same fault. Severity rows carry the
    source split so triage can trust the right channel first.
    """
    sevsrc_bounds = period_bounds(sevsrc_start, sevsrc_end)
    sevsrc_source = conn.execute(
        "SELECT svf.severity AS severity,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(svf.source = 'telemetry'), 0) AS telemetry,"
        " COALESCE(SUM(svf.source = 'customer'), 0) AS customer,"
        " COALESCE(SUM(svf.source = 'operator'), 0) AS operator,"
        " COALESCE(SUM(svf.source = 'inspection'), 0) AS inspection,"
        " COALESCE(SUM(svf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(svf.status IN ('resolved', 'closed')), 0) AS resolved_faults,"
        " COUNT(DISTINCT svf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT svf.connector_id) AS connectors"
        " FROM faults svf"
        " WHERE svf.reported_at >= ? AND svf.reported_at < ?"
        " GROUP BY severity ORDER BY faults DESC, severity", sevsrc_bounds).fetchall()
    sevsrc_total = sum(int(r["faults"]) for r in sevsrc_source)
    sevsrc_rows = band_rows(sevsrc_source, key="severity",
                            labels=("low", "medium", "high", "critical"),
                            ints=("faults", "telemetry", "customer", "operator", "inspection",
                                "open_faults", "resolved_faults", "charge_points",
                                "connectors"))
    for sevsrc_entry in sevsrc_rows:
        sevsrc_entry["telemetry_permille"] = permille_of(
            as_int(sevsrc_entry, "telemetry"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["open_permille"] = permille_of(
            as_int(sevsrc_entry, "open_faults"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["fault_share_permille"] = permille_of(
            as_int(sevsrc_entry, "faults"), sevsrc_total)
    return {
        "period": period_pair(sevsrc_start, sevsrc_end), "severities": sevsrc_rows,
        **totals_of(sevsrc_rows, ("faults", "telemetry", "customer", "open_faults")),
    }
