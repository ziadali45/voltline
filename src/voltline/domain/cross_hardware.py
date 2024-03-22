"""Cross-hardware reports: chargers, plugs and vehicles."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def charge_point_vendor_faults(conn: sqlite3.Connection,
                               vendflt_start: date, vendflt_end: date) -> Record:
    """Faults by charge point vendor in a period.

    Vendor fault league tables punish whoever sold the most chargers.
    Faults per charge point by vendor, unknown vendor apart, is the
    rate procurement should negotiate on.
    """
    vendflt_bounds = period_bounds(vendflt_start, vendflt_end)
    vendflt_source = conn.execute(
        "SELECT COALESCE(vfc.vendor, 'unknown_vendor') AS vendor,"
        " COUNT(DISTINCT vfc.id) AS charge_points,"
        " COUNT(DISTINCT vfc.site_id) AS sites,"
        " COUNT(DISTINCT vfc.model) AS models,"
        " COUNT(vff.id) AS faults,"
        " COALESCE(SUM(vff.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(vff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(vff.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM charge_points vfc LEFT JOIN faults vff ON vff.charge_point_id = vfc.id AND"
        " vff.reported_at >= ? AND vff.reported_at < ?"
        " GROUP BY vendor ORDER BY charge_points DESC, vendor", vendflt_bounds).fetchall()
    vendflt_rows = label_rows(vendflt_source,
                              ints=("charge_points", "sites", "models", "faults", "severe",
                                  "open_faults", "resolved_faults"), strs=("vendor",))
    for vendflt_entry in vendflt_rows:
        vendflt_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(vendflt_entry, "faults"), as_int(vendflt_entry, "charge_points"))
        vendflt_entry["severe_permille"] = permille_of(
            as_int(vendflt_entry, "severe"), as_int(vendflt_entry, "faults"))
        vendflt_entry["open_permille"] = permille_of(
            as_int(vendflt_entry, "open_faults"), as_int(vendflt_entry, "faults"))
    return {
        "period": period_pair(vendflt_start, vendflt_end), "vendors": vendflt_rows,
        **totals_of(vendflt_rows, ("charge_points", "faults", "severe", "open_faults")),
    }
