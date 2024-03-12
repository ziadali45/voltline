"""Cross-demand reports: when and where charging happens."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_start_hour_band_customers(conn: sqlite3.Connection,
                                      hourband_start: date, hourband_end: date) -> Record:
    """Completed sessions by start hour band in a period.

    Hourly profiles are noisy; four day-parts are enough to staff and
    price against. Sessions by start band, with customer spread inside
    each, shows whether evenings are many drivers or the same few.
    """
    hourband_bounds = period_bounds(hourband_start, hourband_end)
    hourband_source = conn.execute(
        "SELECT CASE WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 6 THEN 'night'"
        " WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 12 THEN 'morning' WHEN"
        " CAST(strftime('%H', hbs.started_at) AS INTEGER) < 18 THEN 'afternoon' ELSE"
        " 'evening' END AS hour_band,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(hbs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(hbs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(hbs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(hbs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT hbs.customer_id) AS customers,"
        " COUNT(DISTINCT hbs.connector_id) AS connectors,"
        " COUNT(DISTINCT hbs.vehicle_id) AS vehicles"
        " FROM sessions hbs"
        " WHERE hbs.status = 'completed' AND hbs.ended_at >= ? AND hbs.ended_at < ?"
        " GROUP BY hour_band ORDER BY sessions DESC, hour_band", hourband_bounds).fetchall()
    hourband_total = sum(int(r["sessions"]) for r in hourband_source)
    hourband_rows = band_rows(hourband_source, key="hour_band",
                              labels=("night", "morning", "afternoon", "evening"),
                              ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                  "idle_minutes", "customers", "connectors", "vehicles"))
    for hourband_entry in hourband_rows:
        hourband_entry["session_share_permille"] = permille_of(
            as_int(hourband_entry, "sessions"), hourband_total)
        hourband_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(hourband_entry, "energy_mwh"), as_int(hourband_entry, "sessions"))
        hourband_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(hourband_entry, "sessions"), as_int(hourband_entry, "customers"))
    return {
        "period": period_pair(hourband_start, hourband_end), "bands": hourband_rows,
        **totals_of(hourband_rows, ("sessions", "energy_mwh", "amount_cents")),
    }


def reservation_start_hour_band_outcomes(conn: sqlite3.Connection,
                                         reshour_start: date, reshour_end: date) -> Record:
    """Reservation outcomes by start hour band in a period.

    No-shows cluster by time of day: evening bookings are plans,
    morning bookings are commitments. Outcomes by start band shows
    where hold fees should bite harder.
    """
    reshour_bounds = period_bounds(reshour_start, reshour_end)
    reshour_source = conn.execute(
        "SELECT CASE WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 6 THEN 'night'"
        " WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 12 THEN 'morning' WHEN"
        " CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 18 THEN 'afternoon' ELSE"
        " 'evening' END AS hour_band,"
        " COUNT(*) AS reservations,"
        " COALESCE(SUM(rhb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rhb.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(rhb.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rhb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rhb.status = 'expired'), 0) AS expired,"
        " COALESCE(SUM(rhb.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT rhb.customer_id) AS customers,"
        " COUNT(DISTINCT rhb.connector_id) AS connectors"
        " FROM reservations rhb"
        " WHERE rhb.starts_at >= ? AND rhb.starts_at < ?"
        " GROUP BY hour_band ORDER BY reservations DESC, hour_band", reshour_bounds).fetchall()
    reshour_total = sum(int(r["reservations"]) for r in reshour_source)
    reshour_rows = band_rows(reshour_source, key="hour_band",
                             labels=("night", "morning", "afternoon", "evening"),
                             ints=("reservations", "completed", "booked", "no_show",
                                 "cancelled", "expired", "hold_fees_cents", "customers",
                                 "connectors"))
    for reshour_entry in reshour_rows:
        reshour_entry["no_show_permille"] = permille_of(
            as_int(reshour_entry, "no_show"), as_int(reshour_entry, "reservations"))
        reshour_entry["completion_permille"] = permille_of(
            as_int(reshour_entry, "completed"), as_int(reshour_entry, "reservations"))
        reshour_entry["reservation_share_permille"] = permille_of(
            as_int(reshour_entry, "reservations"), reshour_total)
    return {
        "period": period_pair(reshour_start, reshour_end), "bands": reshour_rows,
        **totals_of(reshour_rows, ("reservations", "completed", "no_show", "hold_fees_cents")),
    }
