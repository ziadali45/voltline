"""Cross-mix reports: demand joined across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_tariff_currency_customers(conn: sqlite3.Connection,
                                      sesscur_start: date, sesscur_end: date) -> Record:
    """Completed sessions by tariff currency and customers in a period.

    Currency exposure is usually read from tariffs, but sessions say
    which currencies drivers actually pay in. Currency rows carry
    customer spread so one fleet cannot masquerade as a market.
    """
    sesscur_bounds = period_bounds(sesscur_start, sesscur_end)
    sesscur_source = conn.execute(
        "SELECT sct.currency AS currency,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(scs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(scs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(scs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(scs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT scs.customer_id) AS customers,"
        " COUNT(DISTINCT scs.connector_id) AS connectors,"
        " COUNT(DISTINCT scs.tariff_id) AS tariffs"
        " FROM sessions scs JOIN tariffs sct ON sct.id = scs.tariff_id"
        " WHERE scs.status = 'completed' AND scs.ended_at >= ? AND scs.ended_at < ?"
        " GROUP BY currency ORDER BY sessions DESC, currency", sesscur_bounds).fetchall()
    sesscur_total = sum(int(r["sessions"]) for r in sesscur_source)
    sesscur_rows = label_rows(sesscur_source,
                              ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                  "idle_minutes", "customers", "connectors", "tariffs"),
                              strs=("currency",))
    for sesscur_entry in sesscur_rows:
        sesscur_entry["session_share_permille"] = permille_of(
            as_int(sesscur_entry, "sessions"), sesscur_total)
        sesscur_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(sesscur_entry, "amount_cents"), as_int(sesscur_entry, "sessions"))
        sesscur_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(sesscur_entry, "sessions"), as_int(sesscur_entry, "customers"))
    return {
        "period": period_pair(sesscur_start, sesscur_end), "currencies": sesscur_rows,
        **totals_of(sesscur_rows, ("sessions", "energy_mwh")),
    }


def reservation_connector_standard_customers(conn: sqlite3.Connection,
                                             resstd_start: date, resstd_end: date) -> Record:
    """Reservations by connector standard and customers in a period.

    Bookings by plug standard plan which plugs to reserve capacity on,
    and customer spread says whether the demand is broad or one
    account. Standard rows carry both beside outcomes.
    """
    resstd_bounds = period_bounds(resstd_start, resstd_end)
    resstd_source = conn.execute(
        "SELECT rsc.standard AS standard,"
        " COUNT(DISTINCT rsc.id) AS connectors,"
        " COUNT(DISTINCT rsc.charge_point_id) AS charge_points,"
        " COUNT(rsr.id) AS reservations,"
        " COALESCE(SUM(rsr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rsr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(rsr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rsr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rsr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT rsr.customer_id) AS customers"
        " FROM connectors rsc LEFT JOIN reservations rsr ON rsr.connector_id = rsc.id AND"
        " rsr.starts_at >= ? AND rsr.starts_at < ?"
        " GROUP BY standard ORDER BY connectors DESC, standard", resstd_bounds).fetchall()
    resstd_rows = band_rows(resstd_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "charge_points", "reservations", "completed",
                                "booked", "no_show", "cancelled", "hold_fees_cents",
                                "customers"))
    for resstd_entry in resstd_rows:
        resstd_entry["no_show_permille"] = permille_of(
            as_int(resstd_entry, "no_show"), as_int(resstd_entry, "reservations"))
        resstd_entry["completion_permille"] = permille_of(
            as_int(resstd_entry, "completed"), as_int(resstd_entry, "reservations"))
        resstd_entry["reservations_per_connector_milli"] = average_milli_or_zero(
            as_int(resstd_entry, "reservations"), as_int(resstd_entry, "connectors"))
    return {
        "period": period_pair(resstd_start, resstd_end), "standards": resstd_rows,
        **totals_of(resstd_rows, ("connectors", "reservations", "hold_fees_cents")),
    }
