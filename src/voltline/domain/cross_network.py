"""Cross-network reports: estate attributes against activity and outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def connector_cable_fault_bands(conn: sqlite3.Connection,
                                cable_start: date, cable_end: date) -> Record:
    """Faults by connector cable length band in a period.

            Short cables strain plugs and long cables get driven over;
            banding faults by reach shows which end of the estate is
            actually breaking. Unknown length is its own band, never
            folded into short. Faults count by reported date.
    """
    cable_bounds = period_bounds(cable_start, cable_end)
    cable_source = conn.execute(
        "SELECT CASE WHEN cn.cable_length_m IS NULL THEN 'unknown'"
        " WHEN cn.cable_length_m <= 3 THEN 'short'"
        " WHEN cn.cable_length_m <= 5 THEN 'standard'"
        " ELSE 'long' END AS cable_band,"
        " COUNT(DISTINCT cn.id) AS connectors, COUNT(cf.id) AS faults,"
        " COALESCE(SUM(cf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cf.status IN ('open', 'acknowledged',"
        " 'in_progress')), 0) AS open_faults"
        " FROM connectors cn LEFT JOIN faults cf"
        " ON cf.connector_id = cn.id AND cf.reported_at >= ?"
        " AND cf.reported_at < ? GROUP BY cable_band", cable_bounds).fetchall()
    cable_total = sum(int(r["faults"]) for r in cable_source)
    cable_rows = band_rows(cable_source, key="cable_band",
                           labels=("unknown", "short", "standard", "long"),
                           ints=("connectors", "faults", "severe", "open_faults"))
    for cable_entry in cable_rows:
        cable_entry["faults_per_connector_milli"] = average_milli_or_zero(
            as_int(cable_entry, "faults"), as_int(cable_entry, "connectors"))
        cable_entry["severe_permille"] = permille_of(
            as_int(cable_entry, "severe"), as_int(cable_entry, "faults"))
    return {
        "period": period_pair(cable_start, cable_end), "bands": cable_rows,
        "faults": cable_total,
        "connectors": sum(as_int(r, "connectors") for r in cable_rows),
        "open_faults": sum(as_int(r, "open_faults") for r in cable_rows),
    }
