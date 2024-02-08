"""Cross-people reports: customer and vehicle attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def vehicle_model_sessions(conn: sqlite3.Connection, modss_start: date, modss_end: date) -> Record:
    """Completed sessions by vehicle model in a period.

    Make-level charging hides one model that charges slowly or idles
    long. Sessions by model, with no-vehicle sessions apart, shows
    which cars actually use the network and how much energy each takes
    per visit.
    """
    modss_bounds = period_bounds(modss_start, modss_end)
    modss_source = conn.execute(
        "SELECT CASE WHEN vms.vehicle_id IS NULL THEN 'no_vehicle' ELSE COALESCE(vmv.model,"
        " 'unknown_model') END AS model,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(vms.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vms.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vms.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(vms.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vms.customer_id) AS customers,"
        " COUNT(DISTINCT vms.vehicle_id) AS vehicles"
        " FROM sessions vms LEFT JOIN vehicles vmv ON vmv.id = vms.vehicle_id"
        " WHERE vms.status = 'completed' AND vms.ended_at >= ? AND vms.ended_at < ?"
        " GROUP BY model ORDER BY sessions DESC, model", modss_bounds).fetchall()
    modss_total = sum(int(r["sessions"]) for r in modss_source)
    modss_rows = label_rows(modss_source,
                            ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                "idle_minutes", "customers", "vehicles"), strs=("model",))
    for modss_entry in modss_rows:
        modss_entry["session_share_permille"] = permille_of(
            as_int(modss_entry, "sessions"), modss_total)
        modss_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(modss_entry, "energy_mwh"), as_int(modss_entry, "sessions"))
        modss_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(modss_entry, "amount_cents"), as_int(modss_entry, "sessions"))
    return {
        "period": period_pair(modss_start, modss_end), "models": modss_rows,
        "sessions": sum(as_int(r, "sessions") for r in modss_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in modss_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in modss_rows),
    }
