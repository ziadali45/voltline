"""Cross-mix reports: demand joined across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of, totals_of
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
