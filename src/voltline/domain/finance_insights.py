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


def payment_method_mix(conn: sqlite3.Connection, mix_start: date,
                       mix_end: date) -> Record:
    """Payments received in a period, split by method and outcome.

    Share and average use completed money only; pending, failed and
    refunded rows are counted beside it, never folded into the share.
    """
    mix_bounds = period_bounds(mix_start, mix_end)
    rows = conn.execute(
        "SELECT pay.method AS method, pay.status AS status,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(pay.amount_cents), 0) AS amount_cents"
        " FROM payments pay WHERE pay.received_at >= ?"
        " AND pay.received_at < ? GROUP BY pay.method, pay.status"
        " ORDER BY pay.method, pay.status", mix_bounds).fetchall()
    def blank_method(method: str) -> Record:
        return {"method": method, "completed_count": 0, "completed_cents": 0,
                "refunded_count": 0, "refunded_cents": 0, "pending_count": 0,
                "failed_count": 0}
    methods: dict[str, Record] = {method: blank_method(method)
                                  for method in PAYMENT_METHODS}
    for row in rows:
        entry = methods.setdefault(str(row["method"]),
                                   blank_method(str(row["method"])))
        payment_status = str(row["status"])
        if payment_status in ("completed", "refunded"):
            for suffix, value in (("count", int(row["payments"])),
                                  ("cents", int(row["amount_cents"]))):
                key = f"{payment_status}_{suffix}"
                entry[key] = as_int(entry, key) + value
        elif payment_status in ("pending", "failed"):
            key = f"{payment_status}_count"
            entry[key] = as_int(entry, key) + int(row["payments"])
    completed_total = sum(as_int(entry, "completed_cents")
                          for entry in methods.values())
    ordered = [methods[method] for method in PAYMENT_METHODS]
    ordered += [entry for name, entry in sorted(methods.items())
                if name not in PAYMENT_METHODS]
    for entry in ordered:
        completed = as_int(entry, "completed_cents")
        count = as_int(entry, "completed_count")
        entry["share_permille"] = (round_ratio(completed * 1000, completed_total)
                                   if completed_total else 0)
        entry["average_completed_milli_cents"] = (
            average_milli(completed, count) if count else 0)
    return {
        "period": period_pair(mix_start, mix_end), "methods": ordered,
        "completed_cents": completed_total,
        "completed_count": sum(as_int(entry, "completed_count") for entry in ordered),
        "refunded_cents": sum(as_int(entry, "refunded_cents") for entry in ordered),
        "pending_count": sum(as_int(entry, "pending_count") for entry in ordered),
        "failed_count": sum(as_int(entry, "failed_count") for entry in ordered),
    }
