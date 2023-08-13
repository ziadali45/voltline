"""Finance read models: recognition, payments, tax and exposure.

All money is integer cents. Sessions recognise revenue when they end;
payments are cash when received. A refund carries no refund timestamp,
so refund reports period-filter on the original receipt date and say so.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair
from voltline.money import average_milli, round_ratio
from voltline.specs_finance import PAYMENT_METHODS
from voltline.store import Record
from voltline.timeutil import period_bounds


def _payment_status_totals(conn: sqlite3.Connection,
                           bounds: tuple[str, str]) -> dict[str, tuple[int, int]]:
    rows = conn.execute(
        "SELECT status, COUNT(*) AS payments,"
        " COALESCE(SUM(amount_cents), 0) AS amount_cents FROM payments"
        " WHERE received_at >= ? AND received_at < ?"
        " AND status IN ('completed', 'refunded') GROUP BY status",
        bounds).fetchall()
    return {str(row["status"]): (int(row["payments"]), int(row["amount_cents"]))
            for row in rows}


def revenue_recognition(conn: sqlite3.Connection, recognition_start: date,
                        recognition_end: date) -> Record:
    """Completed-session revenue by tariff currency, plus cash received.

    Gross is the stored session amount (tax included); net strips the
    stored session tax. Uninvoiced revenue is recognised but not yet
    billed. Cash is completed payments received in the period, with
    refunded receipts shown separately.
    """
    revenue_bounds = period_bounds(recognition_start, recognition_end)
    currency_rows = conn.execute(
        "SELECT tariff.currency AS currency, COUNT(*) AS sessions,"
        " COALESCE(SUM(charging.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(charging.amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(charging.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(charging.amount_cents - charging.tax_cents), 0)"
        "   AS net_cents,"
        " COALESCE(SUM(charging.roaming_partner_id IS NOT NULL), 0)"
        "   AS roaming_sessions,"
        " COALESCE(SUM(CASE WHEN charging.roaming_partner_id IS NOT NULL"
        "   THEN charging.amount_cents ELSE 0 END), 0) AS roaming_cents,"
        " COALESCE(SUM(charging.invoice_id IS NULL), 0) AS uninvoiced_sessions,"
        " COALESCE(SUM(CASE WHEN charging.invoice_id IS NULL"
        "   THEN charging.amount_cents ELSE 0 END), 0) AS uninvoiced_cents"
        " FROM sessions charging JOIN tariffs tariff"
        " ON tariff.id = charging.tariff_id"
        " WHERE charging.status = 'completed' AND charging.ended_at >= ?"
        " AND charging.ended_at < ? GROUP BY tariff.currency"
        " ORDER BY tariff.currency", revenue_bounds).fetchall()
    cash = {status: amount for status, (_count, amount)
            in _payment_status_totals(conn, revenue_bounds).items()}
    by_currency = [dict(row) for row in currency_rows]
    totals = dict.fromkeys(
        ("sessions", "energy_mwh", "gross_cents", "tax_cents", "net_cents",
         "roaming_cents", "uninvoiced_sessions", "uninvoiced_cents"), 0)
    for currency_row in by_currency:
        for total_field in totals:
            totals[total_field] += as_int(currency_row, total_field)
    return {
        "period": period_pair(recognition_start, recognition_end),
        "by_currency": by_currency, **totals,
        "cash_received_cents": cash.get("completed", 0),
        "refunded_receipts_cents": cash.get("refunded", 0),
        "net_cash_cents": cash.get("completed", 0) - cash.get("refunded", 0),
    }
