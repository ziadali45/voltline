"""Cross-charging reports: tariffs, vehicles and bookings against sessions."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def tariff_currency_sessions(conn: sqlite3.Connection,
                             currency_start: date, currency_end: date) -> Record:
    """Completed sessions by tariff currency in a period.

          Currency mix counts tariffs; this counts what each currency
          actually sold, so a dormant foreign tariff cannot read as
          exposure. Amounts stay in their own currency units and are
          never summed across currencies in the totals.
    """
    currency_bounds = period_bounds(currency_start, currency_end)
    currency_source = conn.execute(
        "SELECT tf.currency AS currency, COUNT(DISTINCT tf.id) AS tariffs,"
        " COUNT(ss.id) AS sessions,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(ss.tax_cents), 0) AS tax_cents"
        " FROM tariffs tf LEFT JOIN sessions ss ON ss.tariff_id = tf.id"
        " AND ss.status = 'completed' AND ss.ended_at >= ?"
        " AND ss.ended_at < ? GROUP BY currency"
        " ORDER BY sessions DESC, currency", currency_bounds).fetchall()
    currency_total = sum(int(r["sessions"]) for r in currency_source)
    currency_rows = label_rows(currency_source,
                               ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                   "tax_cents"), strs=("currency",))
    for currency_entry in currency_rows:
        currency_entry["session_share_permille"] = permille_of(
            as_int(currency_entry, "sessions"), currency_total)
        currency_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(currency_entry, "amount_cents"), as_int(currency_entry, "sessions"))
    return {
        "period": period_pair(currency_start, currency_end), "currencies": currency_rows,
        "sessions": currency_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in currency_rows),
    }


def vehicle_make_sessions(conn: sqlite3.Connection, make_start: date, make_end: date) -> Record:
    """Completed sessions by vehicle make in a period.

          Fleet mix counts registered vehicles; this counts which makes
          actually charge. Sessions with no vehicle recorded are their
          own row, because folding them into an unknown make would
          invent a fleet that may not exist.
    """
    make_bounds = period_bounds(make_start, make_end)
    make_source = conn.execute(
        "SELECT CASE WHEN ss.vehicle_id IS NULL THEN 'no_vehicle'"
        " ELSE COALESCE(vh.make, 'unknown_make') END AS make,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT ss.customer_id) AS customers,"
        " COUNT(DISTINCT ss.vehicle_id) AS vehicles"
        " FROM sessions ss LEFT JOIN vehicles vh ON vh.id = ss.vehicle_id"
        " WHERE ss.status = 'completed' AND ss.ended_at >= ?"
        " AND ss.ended_at < ? GROUP BY make ORDER BY sessions DESC, make",
        make_bounds).fetchall()
    make_total = sum(int(r["sessions"]) for r in make_source)
    make_rows = label_rows(make_source,
                           ints=("sessions", "energy_mwh", "amount_cents", "customers",
                               "vehicles"), strs=("make",))
    for make_entry in make_rows:
        make_entry["session_share_permille"] = permille_of(
            as_int(make_entry, "sessions"), make_total)
        make_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(make_entry, "energy_mwh"), as_int(make_entry, "sessions"))
    return {
        "period": period_pair(make_start, make_end), "makes": make_rows,
        "sessions": make_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in make_rows),
    }
