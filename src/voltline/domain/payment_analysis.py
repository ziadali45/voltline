"""Payment analysis: method, status, allocation and timing shape.

Read models over payments received in a period. Completed money is
what actually arrived; refunded money is reported beside it, never
netted away silently, and payment references are counted for
presence only -- the reference text itself is never rendered.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, band_rows, period_pair, permille_of, typed_row
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def method_mix(conn: sqlite3.Connection, method_start: date, method_end: date) -> Record:
    """Payments by method, completed and refunded kept apart.

    Every method appears even with no traffic, so a missing channel
    reads as zero rather than vanishing from the mix. Share is of
    completed cents; net is completed minus refunded per method.
    """
    method_bounds = period_bounds(method_start, method_end)
    method_source = method_source = conn.execute(
        "SELECT pm.method AS method, COUNT(*) AS payments,"
        " COALESCE(SUM(pm.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(CASE WHEN pm.status = 'completed' THEN pm.amount_cents END), 0)"
        " AS completed_cents,"
        " COALESCE(SUM(pm.status = 'refunded'), 0) AS refunded_payments,"
        " COALESCE(SUM(CASE WHEN pm.status = 'refunded' THEN pm.amount_cents END), 0)"
        " AS refunded_cents, COUNT(DISTINCT pm.customer_id) AS customers"
        " FROM payments pm WHERE pm.received_at >= ? AND pm.received_at < ?"
        " GROUP BY pm.method", method_bounds).fetchall()
    completed_total = sum(int(r["completed_cents"]) for r in method_source)
    method_rows = band_rows(method_source, key="method",
                            labels=("card", "bank_transfer", "wallet", "cash"),
                            ints=("payments", "completed_payments", "completed_cents",
                                "refunded_payments", "refunded_cents", "customers"))
    for method_entry in method_rows:
        method_done = as_int(method_entry, "completed_payments")
        method_cents = as_int(method_entry, "completed_cents")
        method_entry["net_cents"] = method_cents - as_int(method_entry, "refunded_cents")
        method_entry["average_completed_milli_cents"] = (
            average_milli_or_zero(method_cents, method_done) if method_done else 0)
        method_entry["share_permille"] = permille_of(method_cents, completed_total)
    return {
        "period": period_pair(method_start, method_end), "methods": method_rows,
        **common.totals_of(method_rows, ("payments", "completed_cents", "refunded_cents",
                                         "net_cents")),
        "methods_in_use": sum(1 for r in method_rows if as_int(r, "payments")),
    }


def status_mix(conn: sqlite3.Connection, status_start: date, status_end: date) -> Record:
    """Payments by lifecycle status with reference coverage.

    Pending and failed payments are named even when the period has
    none, because their absence is itself the healthy signal.
    References are counted, never shown: the text can carry bank
    details that a report has no business echoing.
    """
    status_bounds = period_bounds(status_start, status_end)
    status_source = conn.execute(
        "SELECT ps.status AS status, COUNT(*) AS payments,"
        " COALESCE(SUM(ps.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT ps.customer_id) AS customers,"
        " COALESCE(SUM(ps.reference IS NOT NULL), 0) AS referenced,"
        " COALESCE(SUM(ps.invoice_id IS NOT NULL), 0) AS allocated"
        " FROM payments ps WHERE ps.received_at >= ? AND ps.received_at < ?"
        " GROUP BY ps.status", status_bounds).fetchall()
    status_amount_total = sum(int(r["amount_cents"]) for r in status_source)
    status_rows = band_rows(status_source, key="status",
                            labels=("pending", "completed", "failed", "refunded"),
                            ints=("payments", "amount_cents", "customers", "referenced",
                                "allocated"))
    for status_entry in status_rows:
        status_count = as_int(status_entry, "payments")
        status_cents = as_int(status_entry, "amount_cents")
        status_entry["share_permille"] = permille_of(status_cents, status_amount_total)
        status_entry["referenced_permille"] = permille_of(
            as_int(status_entry, "referenced"), status_count)
        status_entry["average_milli_cents"] = average_milli_or_zero(status_cents, status_count)
    return {
        "period": period_pair(status_start, status_end), "statuses": status_rows,
        **common.totals_of(status_rows, ("payments", "amount_cents", "referenced",
                                         "allocated")),
    }


def customer_payments(conn: sqlite3.Connection, payer_start: date,
                      payer_end: date, *, limit: int = 20) -> Record:
    """Who actually paid in the period, quiet customers included.

    Ranked by net cents (completed minus refunded). Customers with
    no payment in the window stay listed at zero so collections can
    see the silent accounts beside the payers, not instead of them.
    """
    common.validate_limit(limit, 421)
    payer_bounds = period_bounds(payer_start, payer_end)
    payer_source = conn.execute(
        "SELECT pyc.id AS customer_id, pyc.name AS customer_name,"
        " pyc.status AS customer_status, COUNT(pyp.id) AS payments,"
        " COALESCE(SUM(CASE WHEN pyp.status = 'completed'"
        " THEN pyp.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(CASE WHEN pyp.status = 'refunded'"
        " THEN pyp.amount_cents END), 0) AS refunded_cents,"
        " COUNT(DISTINCT pyp.method) AS methods,"
        " COALESCE(MAX(pyp.received_at), '') AS last_received_at"
        " FROM customers pyc LEFT JOIN payments pyp ON pyp.customer_id = pyc.id"
        " AND pyp.received_at >= ? AND pyp.received_at < ?"
        " GROUP BY pyc.id, pyc.name, pyc.status"
        " ORDER BY completed_cents - refunded_cents DESC, pyc.id",
        payer_bounds).fetchall()
    payer_rows: list[Record] = []
    for payer_row in payer_source[:limit]:
        payer_entry = typed_row(
            payer_row, ints=("customer_id", "payments", "completed_cents",
                             "refunded_cents", "methods"),
            strs=("customer_name", "customer_status", "last_received_at"))
        payer_entry["net_cents"] = (as_int(payer_entry, "completed_cents")
                                    - as_int(payer_entry, "refunded_cents"))
        payer_rows.append(payer_entry)
    return {
        "period": period_pair(payer_start, payer_end), "customers": payer_rows,
        "customer_count": len(payer_source),
        "paying_customers": sum(1 for r in payer_source if int(r["payments"])),
        "silent_customers": sum(1 for r in payer_source if not int(r["payments"])),
        "truncated": len(payer_source) > limit, "limit": limit,
    }


def allocation_profile(conn: sqlite3.Connection, alloc_start: date,
                       alloc_end: date) -> Record:
    """Completed money tied to an invoice against money on account.

    Unallocated payments cut the customer balance but settle no
    invoice; a growing unallocated share means cash is arriving
    faster than billing can claim it. Refunded money is counted
    apart so it cannot inflate either bucket.
    """
    alloc_bounds = period_bounds(alloc_start, alloc_end)
    alloc_all = conn.execute(
        "SELECT CASE WHEN pa.invoice_id IS NULL THEN 'unallocated'"
        " ELSE 'allocated' END AS allocation, COUNT(*) AS payments,"
        " COALESCE(SUM(pa.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT pa.customer_id) AS customers,"
        " COUNT(DISTINCT pa.invoice_id) AS invoices"
        " FROM payments pa WHERE pa.status = 'completed'"
        " AND pa.received_at >= ? AND pa.received_at < ?"
        " GROUP BY allocation", alloc_bounds).fetchall()
    alloc_total = sum(int(r["amount_cents"]) for r in alloc_all)
    alloc_rows = band_rows(alloc_all, key="allocation", labels=("allocated", "unallocated"),
                           ints=("payments", "amount_cents", "customers", "invoices"))
    for alloc_entry in alloc_rows:
        alloc_count = as_int(alloc_entry, "payments")
        alloc_cents = as_int(alloc_entry, "amount_cents")
        alloc_entry["share_permille"] = permille_of(alloc_cents, alloc_total)
        alloc_entry["average_milli_cents"] = average_milli_or_zero(alloc_cents, alloc_count)
    refunded_row = conn.execute(
        "SELECT COUNT(*) AS payments, COALESCE(SUM(pr.amount_cents), 0) AS amount_cents"
        " FROM payments pr WHERE pr.status = 'refunded'"
        " AND pr.received_at >= ? AND pr.received_at < ?",
        alloc_bounds).fetchone()
    return {
        "period": period_pair(alloc_start, alloc_end), "allocations": alloc_rows,
        "completed_cents": alloc_total,
        "refunded_payments": int(refunded_row["payments"]),
        "refunded_cents": int(refunded_row["amount_cents"]),
    }
