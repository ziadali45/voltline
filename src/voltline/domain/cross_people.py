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


def customer_email_domain_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer email domain.

    A mail provider quietly filtering one domain looks like a template
    problem until delivery is split by recipient domain. This groups
    notifications by the customer's email domain; addresses themselves
    never leave the row.
    """
    edom_source = conn.execute(
        "SELECT CASE WHEN instr(edc.email, '@') > 0 THEN substr(edc.email, instr(edc.email,"
        " '@') + 1) ELSE 'no_domain' END AS email_domain,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(edn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(edn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(edn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT edn.customer_id) AS customers,"
        " COUNT(DISTINCT edn.channel) AS channels,"
        " COUNT(DISTINCT edn.template) AS templates"
        " FROM notifications edn JOIN customers edc ON edc.id = edn.customer_id"
        " GROUP BY email_domain ORDER BY notifications DESC, email_domain").fetchall()
    edom_rows = label_rows(edom_source,
                           ints=("notifications", "sent", "failed", "queued", "customers",
                               "channels", "templates"), strs=("email_domain",))
    for edom_entry in edom_rows:
        edom_entry["sent_permille"] = permille_of(
            as_int(edom_entry, "sent"), as_int(edom_entry, "notifications"))
        edom_entry["failure_permille"] = permille_of(
            as_int(edom_entry, "failed"), as_int(edom_entry, "notifications"))
        edom_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(edom_entry, "notifications"), as_int(edom_entry, "customers"))
    return {
        "domains": edom_rows,
        "notifications": sum(as_int(r, "notifications") for r in edom_rows),
        "sent": sum(as_int(r, "sent") for r in edom_rows),
        "failed": sum(as_int(r, "failed") for r in edom_rows),
        "queued": sum(as_int(r, "queued") for r in edom_rows),
    }
