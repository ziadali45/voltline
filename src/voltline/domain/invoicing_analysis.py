"""Invoicing analysis: collection rate, payment behaviour, tax mix.

Read models over invoices and payments. Outstanding is always total
minus paid computed from stored fields; void and draft invoices are
excluded from collection denominators and named apart, because
money never billed cannot be uncollected.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def collection_rate(conn: sqlite3.Connection, rate_start: date,
                    rate_end: date, *, limit: int = 20) -> Record:
    """Billed against collected per customer for period invoices.

    Invoices are selected by period end in the window. Collection
    permille divides paid by billed on issued, overdue and paid
    invoices only; drafts and voids are counted separately.
    """
    validate_limit(limit, maximum=277)
    rate_window = (rate_start.isoformat(), rate_end.isoformat())
    collection_source = conn.execute(
        "SELECT cc.id AS customer_id, cc.name AS customer_name,"
        " COUNT(ci.id) AS invoices,"
        " COALESCE(SUM(ci.total_cents), 0) AS billed_cents,"
        " COALESCE(SUM(ci.paid_cents), 0) AS collected_cents,"
        " COALESCE(SUM(ci.total_cents - ci.paid_cents), 0) AS outstanding_cents,"
        " COALESCE(SUM(ci.status = 'paid'), 0) AS paid_invoices,"
        " COALESCE(SUM(ci.status = 'overdue'), 0) AS overdue_invoices"
        " FROM customers cc JOIN invoices ci ON ci.customer_id = cc.id"
        " AND ci.status IN ('issued', 'overdue', 'paid')"
        " AND ci.period_end >= ? AND ci.period_end <= ?"
        " GROUP BY cc.id, cc.name ORDER BY outstanding_cents DESC, cc.id",
        rate_window).fetchall()
    excluded = conn.execute(
        "SELECT COALESCE(SUM(status = 'draft'), 0) AS draft_invoices,"
        " COALESCE(SUM(status = 'void'), 0) AS void_invoices"
        " FROM invoices WHERE period_end >= ? AND period_end <= ?",
        rate_window).fetchone()
    rate_rows: list[Record] = []
    for row in collection_source[:limit]:
        entry = typed_row(row, ints=("customer_id", "invoices", "billed_cents",
                                     "collected_cents", "outstanding_cents",
                                     "paid_invoices", "overdue_invoices"), strs=("customer_name",))
        entry["collection_permille"] = permille_of(
            as_int(entry, "collected_cents"), as_int(entry, "billed_cents"))
        entry["average_invoice_milli_cents"] = average_milli(
            as_int(entry, "billed_cents"), as_int(entry, "invoices"))
        rate_rows.append(entry)
    billed = sum(as_int(r, "billed_cents") for r in rate_rows)
    collected = sum(as_int(r, "collected_cents") for r in rate_rows)
    return {
        "period": period_pair(rate_start, rate_end), "customers": rate_rows,
        "customer_total": len(collection_source), "truncated": len(collection_source) > limit,
        "billed_cents": billed, "collected_cents": collected,
        "outstanding_cents": billed - collected,
        "collection_permille": permille_of(collected, billed),
        "draft_invoices": int(excluded["draft_invoices"]),
        "void_invoices": int(excluded["void_invoices"]),
    }


def payment_behaviour(conn: sqlite3.Connection, behaviour_start: date,
                      behaviour_end: date, *, limit: int = 20) -> Record:
    """How customers pay: method mix, lateness and partial payments.

    Lateness is whole days from invoice due date to payment receipt
    for allocated payments; unallocated payments count apart because
    they say nothing about invoice discipline.
    """
    validate_limit(limit, maximum=281)
    behaviour_window = period_bounds(behaviour_start, behaviour_end)
    behaviour_source = conn.execute(
        "SELECT bc.id AS customer_id, bc.name AS customer_name,"
        " COUNT(bp.id) AS payments,"
        " COALESCE(SUM(bp.amount_cents), 0) AS paid_cents,"
        " COALESCE(SUM(bp.method = 'card'), 0) AS card_payments,"
        " COALESCE(SUM(bp.method = 'bank_transfer'), 0) AS bank_payments,"
        " COALESCE(SUM(bp.method = 'wallet'), 0) AS wallet_payments,"
        " COALESCE(SUM(bp.method = 'cash'), 0) AS cash_payments,"
        " COALESCE(SUM(bp.invoice_id IS NULL), 0) AS unallocated,"
        " COALESCE(SUM(CAST(julianday(substr(bp.received_at, 1, 10))"
        " - julianday(bi.due_on) AS INTEGER)), 0) AS late_days_total,"
        " COALESCE(SUM(bi.id IS NOT NULL), 0) AS allocated"
        " FROM customers bc JOIN payments bp ON bp.customer_id = bc.id"
        " AND bp.status = 'completed' AND bp.received_at >= ?"
        " AND bp.received_at < ?"
        " LEFT JOIN invoices bi ON bi.id = bp.invoice_id"
        " GROUP BY bc.id, bc.name ORDER BY paid_cents DESC, bc.id",
        behaviour_window).fetchall()
    behaviour_rows: list[Record] = []
    for row in behaviour_source[:limit]:
        entry = typed_row(row, ints=("customer_id", "payments", "paid_cents",
                                     "card_payments", "bank_payments",
                                     "wallet_payments", "cash_payments",
                                     "unallocated", "late_days_total",
                                     "allocated"), strs=("customer_name",))
        entry["average_late_milli_days"] = average_milli(
            as_int(entry, "late_days_total"),
            as_int(entry, "allocated")) if entry["allocated"] else 0
        entry["average_payment_milli_cents"] = average_milli(
            as_int(entry, "paid_cents"), as_int(entry, "payments"))
        behaviour_rows.append(entry)
    return {
        "period": period_pair(behaviour_start, behaviour_end),
        "customers": behaviour_rows, "customer_total": len(behaviour_source),
        "truncated": len(behaviour_source) > limit,
        "payments": sum(as_int(r, "payments") for r in behaviour_rows),
        "paid_cents": sum(as_int(r, "paid_cents") for r in behaviour_rows),
        "unallocated": sum(as_int(r, "unallocated") for r in behaviour_rows),
    }


def tax_rate_mix(conn: sqlite3.Connection, tax_start: date,
                 tax_end: date) -> Record:
    """Invoice tax by applied rate, with effective tax share.

    Session-level tax already inside amounts surfaces as rate zero
    with non-zero tax; that row is labelled by its rate so finance
    can see how much tax arrived through tariffs instead.
    """
    tax_window = (tax_start.isoformat(), tax_end.isoformat())
    tax_source = conn.execute(
        "SELECT ti.tax_bps AS tax_bps, COUNT(*) AS invoices,"
        " COALESCE(SUM(ti.subtotal_cents), 0) AS subtotal_cents,"
        " COALESCE(SUM(ti.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(ti.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ti.paid_cents), 0) AS paid_cents,"
        " COUNT(DISTINCT ti.customer_id) AS customers"
        " FROM invoices ti WHERE ti.status IN ('issued', 'overdue', 'paid')"
        " AND ti.period_end >= ? AND ti.period_end <= ?"
        " GROUP BY ti.tax_bps ORDER BY ti.tax_bps", tax_window).fetchall()
    tax_rows: list[Record] = []
    for row in tax_source:
        entry = typed_row(row, ints=("tax_bps", "invoices", "subtotal_cents",
                                     "tax_cents", "total_cents",
                                     "paid_cents", "customers"))
        entry["effective_tax_permille"] = permille_of(
            as_int(entry, "tax_cents"), as_int(entry, "subtotal_cents"))
        entry["collection_permille"] = permille_of(as_int(entry, "paid_cents"),
                                                  as_int(entry, "total_cents"))
        tax_rows.append(entry)
    return {
        "period": period_pair(tax_start, tax_end), "rates": tax_rows,
        "invoices": sum(as_int(r, "invoices") for r in tax_rows),
        "subtotal_cents": sum(as_int(r, "subtotal_cents") for r in tax_rows),
        "tax_cents": sum(as_int(r, "tax_cents") for r in tax_rows),
        "total_cents": sum(as_int(r, "total_cents") for r in tax_rows),
    }


def partial_payment_profile(conn: sqlite3.Connection, partial_start: date,
                            partial_end: date) -> Record:
    """Open invoices by paid share band, money still at risk.

    Bands are unpaid, under half, half to under-full; fully paid
    invoices are excluded because they are no longer exposure, and
    their count is reported so the denominator is visible.
    """
    partial_window = (partial_start.isoformat(), partial_end.isoformat())
    partial_source = conn.execute(
        "SELECT CASE WHEN pi.paid_cents = 0 THEN 'unpaid'"
        " WHEN pi.paid_cents * 2 < pi.total_cents THEN 'under_half'"
        " ELSE 'half_to_full' END AS band, COUNT(*) AS invoices,"
        " COALESCE(SUM(pi.total_cents), 0) AS billed_cents,"
        " COALESCE(SUM(pi.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(pi.total_cents - pi.paid_cents), 0) AS outstanding_cents,"
        " COUNT(DISTINCT pi.customer_id) AS customers"
        " FROM invoices pi WHERE pi.status IN ('issued', 'overdue')"
        " AND pi.period_end >= ? AND pi.period_end <= ? GROUP BY band",
        partial_window).fetchall()
    settled = conn.execute(
        "SELECT COUNT(*) AS paid_invoices FROM invoices"
        " WHERE status = 'paid' AND period_end >= ? AND period_end <= ?",
        partial_window).fetchone()
    partial_found = {str(r["band"]): dict(r) for r in partial_source}
    partial_rows: list[Record] = []
    for label in ("unpaid", "under_half", "half_to_full"):
        cell = partial_found.get(label, {"invoices": 0, "billed_cents": 0, "paid_cents": 0,
                                 "outstanding_cents": 0, "customers": 0})
        partial_rows.append({
            "band": label, "invoices": as_int(cell, "invoices"),
            "billed_cents": as_int(cell, "billed_cents"),
            "paid_cents": as_int(cell, "paid_cents"),
            "outstanding_cents": as_int(cell, "outstanding_cents"),
            "customers": as_int(cell, "customers"),
            "paid_share_permille": permille_of(
                as_int(cell, "paid_cents"), as_int(cell, "billed_cents"))})
    return {
        "period": period_pair(partial_start, partial_end),
        "bands": partial_rows,
        "open_invoices": sum(as_int(r, "invoices") for r in partial_rows),
        "outstanding_cents": sum(
            as_int(r, "outstanding_cents") for r in partial_rows),
        "paid_invoices": int(settled["paid_invoices"]),
    }


def invoice_size_bands(conn: sqlite3.Connection, size_start: date,
                       size_end: date) -> Record:
    """Billed invoices by total size, collection per band.

    Bands are under 10, 10-50, 50-200 and 200-plus in major units
    (cents thresholds stated in the query). Small-invoice collection
    problems hide inside averages; per-band collection exposes them.
    """
    size_window = (size_start.isoformat(), size_end.isoformat())
    size_source = conn.execute(
        "SELECT CASE WHEN total_cents < 1000 THEN 'under_10'"
        " WHEN total_cents < 5000 THEN '10_to_50'"
        " WHEN total_cents < 20000 THEN '50_to_200'"
        " ELSE '200_plus' END AS band, COUNT(*) AS invoices,"
        " COALESCE(SUM(total_cents), 0) AS billed_cents,"
        " COALESCE(SUM(paid_cents), 0) AS collected_cents,"
        " COALESCE(SUM(status = 'overdue'), 0) AS overdue_invoices,"
        " COUNT(DISTINCT customer_id) AS customers"
        " FROM invoices WHERE status IN ('issued', 'overdue', 'paid')"
        " AND period_end >= ? AND period_end <= ? GROUP BY band",
        size_window).fetchall()
    size_found = {str(r["band"]): dict(r) for r in size_source}
    total_invoices = sum(as_int(r, "invoices") for r in size_found.values())
    size_rows: list[Record] = []
    for label in ("under_10", "10_to_50", "50_to_200", "200_plus"):
        cell = size_found.get(label, {"invoices": 0, "billed_cents": 0,
                                 "collected_cents": 0, "overdue_invoices": 0,
                                 "customers": 0})
        size_rows.append({
            "invoices": as_int(cell, "invoices"), "band": label,
            "billed_cents": as_int(cell, "billed_cents"), "live": as_int(cell, "invoices") > 0,
            "collected_cents": as_int(cell, "collected_cents"),
            "overdue_invoices": as_int(cell, "overdue_invoices"),
            "customers": as_int(cell, "customers"), "band_label": label,
            "invoice_share_permille": permille_of(
                as_int(cell, "invoices"), total_invoices),
            "collection_permille": permille_of(
                as_int(cell, "collected_cents"), as_int(cell, "billed_cents")),
            "average_total_milli_cents": average_milli(
                as_int(cell, "billed_cents"),
                as_int(cell, "invoices")) if cell["invoices"] else 0})
    return {
        "period": period_pair(size_start, size_end), "bands": size_rows,
        "invoices": total_invoices,
        "billed_cents": sum(as_int(r, "billed_cents") for r in size_rows),
        "collected_cents": sum(as_int(r, "collected_cents") for r in size_rows),
    }
