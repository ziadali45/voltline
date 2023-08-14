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


def refund_audit(conn: sqlite3.Connection, refund_start: date,
                 refund_end: date) -> Record:
    """Refunded payments whose original receipt fell in the period.

    The refund rate is refunded over decided money (completed plus
    refunded receipts) in permille. Repeat-refund customers and the
    largest single refund are named for follow-up.
    """
    refund_bounds = period_bounds(refund_start, refund_end)
    refund_rows = conn.execute(
        "SELECT pay.id AS payment_id, pay.customer_id AS customer_id,"
        " buyer.name AS customer_name, pay.invoice_id AS invoice_id,"
        " pay.amount_cents AS amount_cents, pay.method AS method,"
        " pay.reference AS reference, pay.received_at AS received_at"
        " FROM payments pay JOIN customers buyer ON buyer.id = pay.customer_id"
        " WHERE pay.status = 'refunded' AND pay.received_at >= ?"
        " AND pay.received_at < ? ORDER BY pay.amount_cents DESC, pay.id",
        refund_bounds).fetchall()
    decided_amounts = {status: amount for status, (_n, amount)
                       in _payment_status_totals(conn, refund_bounds).items()}
    by_method: dict[str, Record] = {}
    by_customer: dict[int, Record] = {}
    refunds: list[Record] = []
    for row in refund_rows:
        refunds.append(dict(row))
        method_entry = by_method.setdefault(str(row["method"]), {
            "method": row["method"], "refunds": 0, "refunded_cents": 0})
        method_entry["refunds"] = as_int(method_entry, "refunds") + 1
        method_entry["refunded_cents"] = (
            as_int(method_entry, "refunded_cents") + int(row["amount_cents"]))
        customer_entry = by_customer.setdefault(int(row["customer_id"]), {
            "customer_id": row["customer_id"], "customer_name": row["customer_name"],
            "refunds": 0,
            "refunded_cents": 0})
        customer_entry["refunds"] = as_int(customer_entry, "refunds") + 1
        customer_entry["refunded_cents"] = (
            as_int(customer_entry, "refunded_cents") + int(row["amount_cents"]))
    refunded_total = decided_amounts.get("refunded", 0)
    completed_total = decided_amounts.get("completed", 0)
    decided_total = refunded_total + completed_total
    return {
        "period": period_pair(refund_start, refund_end),
        "refunds": refunds, "refund_count": len(refunds),
        "refunded_cents": refunded_total, "completed_cents": completed_total,
        "refund_rate_permille": (round_ratio(refunded_total * 1000, decided_total)
                                 if decided_total else 0),
        "by_method": [by_method[name] for name in sorted(by_method)],
        "by_customer": sorted(by_customer.values(),
                              key=lambda entry: (-as_int(entry, "refunded_cents"),
                                                 as_int(entry, "customer_id"))),
        "repeat_customers": sum(1 for entry in by_customer.values()
                                if as_int(entry, "refunds") >= 2),
        "invoices_affected": len({row["invoice_id"] for row in refunds
                                  if row["invoice_id"] is not None}),
        "largest_refund": refunds[0] if refunds else None,
        "period_basis": "original receipt date; refunds carry no timestamp",
    }
