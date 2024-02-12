"""Cross-energy reports: meter energy against estate."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero, average_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def meter_power_band_sessions(conn: sqlite3.Connection,
                              mpband_start: date, mpband_end: date) -> Record:
    """Meter readings by delivered power band in a period.

    Nameplate power says what a plug could deliver; meter samples say
    what it did. Banding readings by delivered power, unknown power
    apart, shows whether rapid plugs spend their lives delivering
    rapid power.
    """
    mpband_bounds = period_bounds(mpband_start, mpband_end)
    mpband_source = conn.execute(
        "SELECT CASE WHEN mpr.power_kw_milli IS NULL THEN 'unknown' WHEN mpr.power_kw_milli"
        " < 7000 THEN 'under_7kw' WHEN mpr.power_kw_milli < 22000 THEN '7_to_21kw' WHEN"
        " mpr.power_kw_milli < 50000 THEN '22_to_49kw' ELSE '50_plus_kw' END AS power_band,"
        " COUNT(*) AS readings,"
        " COUNT(DISTINCT mpr.session_id) AS sessions,"
        " COUNT(DISTINCT mps.customer_id) AS customers,"
        " COUNT(DISTINCT mps.connector_id) AS connectors,"
        " COALESCE(MAX(mpr.meter_mwh) - MIN(mpr.meter_mwh), 0) AS meter_span_mwh,"
        " COALESCE(MAX(mpr.power_kw_milli), 0) AS max_power_kw_milli,"
        " COALESCE(MIN(mpr.power_kw_milli), 0) AS min_power_kw_milli,"
        " COALESCE(SUM(mpr.power_kw_milli), 0) AS power_kw_milli_total"
        " FROM meter_readings mpr JOIN sessions mps ON mps.id = mpr.session_id"
        " WHERE mpr.recorded_at >= ? AND mpr.recorded_at < ?"
        " GROUP BY power_band ORDER BY readings DESC, power_band", mpband_bounds).fetchall()
    mpband_total = sum(int(r["readings"]) for r in mpband_source)
    mpband_rows = band_rows(mpband_source, key="power_band",
                            labels=("unknown", "under_7kw", "7_to_21kw", "22_to_49kw",
                                "50_plus_kw"),
                            ints=("readings", "sessions", "customers", "connectors",
                                "meter_span_mwh", "max_power_kw_milli", "min_power_kw_milli",
                                "power_kw_milli_total"))
    for mpband_entry in mpband_rows:
        mpband_entry["reading_share_permille"] = permille_of(
            as_int(mpband_entry, "readings"), mpband_total)
        mpband_entry["readings_per_session_milli"] = average_milli_or_zero(
            as_int(mpband_entry, "readings"), as_int(mpband_entry, "sessions"))
        mpband_entry["average_power_kw_milli"] = average_or_zero(
            as_int(mpband_entry, "power_kw_milli_total"), as_int(mpband_entry, "readings"))
    return {
        "period": period_pair(mpband_start, mpband_end), "bands": mpband_rows,
        **totals_of(mpband_rows, ("readings",)),
    }
