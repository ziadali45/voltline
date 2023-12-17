"""Payment analysis: method, status, allocation and timing shape.

Read models over payments received in a period. Completed money is
what actually arrived; refunded money is reported beside it, never
netted away silently, and payment references are counted for
presence only -- the reference text itself is never rendered.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.errors import ValidationError
from voltline.money import average_milli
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
    method_found = {str(r["method"]): r for r in method_source}
    completed_total = sum(int(r["completed_cents"]) for r in method_source)
    method_rows: list[Record] = []
    for method_label in ("card", "bank_transfer", "wallet", "cash"):
        method_row = method_found.get(method_label)
        if method_row is None:
            method_rows.append({
                "method": method_label, "payments": 0, "completed_payments": 0,
                "completed_cents": 0, "refunded_payments": 0, "refunded_cents": 0,
                "net_cents": 0, "customers": 0, "share_permille": 0,
                "average_completed_milli_cents": 0})
        else:
            method_entry = typed_row(
                method_row, ints=("payments", "completed_payments", "completed_cents",
                                  "refunded_payments", "refunded_cents", "customers"),
                strs=("method",))
            method_done = as_int(method_entry, "completed_payments")
            method_cents = as_int(method_entry, "completed_cents")
            method_entry["net_cents"] = method_cents - as_int(method_entry, "refunded_cents")
            method_entry["average_completed_milli_cents"] = (
                average_milli(method_cents, method_done) if method_done else 0)
            method_entry["share_permille"] = permille_of(method_cents, completed_total)
            method_rows.append(method_entry)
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
    status_found = {str(r["status"]): r for r in status_source}
    status_amount_total = sum(int(r["amount_cents"]) for r in status_source)
    status_rows: list[Record] = []
    for status_label in ("pending", "completed", "failed", "refunded"):
        status_row = status_found.get(status_label)
        if status_row is None:
            status_rows.append({
                "status": status_label, "payments": 0, "amount_cents": 0,
                "customers": 0, "referenced": 0, "allocated": 0, "share_permille": 0,
                "referenced_permille": 0, "average_milli_cents": 0})
        else:
            status_entry = typed_row(
                status_row, ints=("payments", "amount_cents", "customers",
                                  "referenced", "allocated"), strs=("status",))
            status_count = as_int(status_entry, "payments")
            status_cents = as_int(status_entry, "amount_cents")
            status_entry["share_permille"] = permille_of(status_cents, status_amount_total)
            status_entry["referenced_permille"] = permille_of(
                as_int(status_entry, "referenced"), status_count)
            status_entry["average_milli_cents"] = average_milli(status_cents, status_count)
            status_rows.append(status_entry)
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
    alloc_found = {str(r["allocation"]): r for r in alloc_all}
    alloc_total = sum(int(r["amount_cents"]) for r in alloc_all)
    alloc_rows: list[Record] = []
    for alloc_label in ("allocated", "unallocated"):
        alloc_row = alloc_found.get(alloc_label)
        if alloc_row is None:
            alloc_rows.append({
                "allocation": alloc_label, "payments": 0, "amount_cents": 0,
                "customers": 0, "invoices": 0, "share_permille": 0,
                "average_milli_cents": 0})
        else:
            alloc_entry = typed_row(
                alloc_row, ints=("payments", "amount_cents", "customers", "invoices"),
                strs=("allocation",))
            alloc_count = as_int(alloc_entry, "payments")
            alloc_cents = as_int(alloc_entry, "amount_cents")
            alloc_entry["share_permille"] = permille_of(alloc_cents, alloc_total)
            alloc_entry["average_milli_cents"] = average_milli(alloc_cents, alloc_count)
            alloc_rows.append(alloc_entry)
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


def daily_profile(conn: sqlite3.Connection, daily_start: date,
                  daily_end: date) -> Record:
    """Net cash by received day, quiet days kept at zero.

    The window is capped at 92 days and refused loudly beyond it
    rather than truncated: a daily series that silently drops its
    tail would misstate the cumulative line it exists to show.
    """
    daily_span = (daily_end - daily_start).days
    if daily_span < 0 or daily_span > 91:
        raise ValidationError(
            "daily profile window must be 1 to 92 days", code="bad_window")
    daily_bounds = period_bounds(daily_start, daily_end)
    daily_source = conn.execute(
        "SELECT substr(pd.received_at, 1, 10) AS received_day,"
        " COALESCE(SUM(pd.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(CASE WHEN pd.status = 'completed'"
        " THEN pd.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(pd.status = 'refunded'), 0) AS refunded_payments,"
        " COALESCE(SUM(CASE WHEN pd.status = 'refunded'"
        " THEN pd.amount_cents END), 0) AS refunded_cents"
        " FROM payments pd WHERE pd.received_at >= ? AND pd.received_at < ?"
        " GROUP BY received_day", daily_bounds).fetchall()
    daily_found = {str(r["received_day"]): r for r in daily_source}
    daily_rows: list[Record] = []
    cumulative_net = 0
    for daily_offset in range(daily_span + 1):
        daily_label = (daily_start + timedelta(days=daily_offset)).isoformat()
        daily_row = daily_found.get(daily_label)
        if daily_row is None:
            daily_entry: Record = {
                "received_day": daily_label, "completed_payments": 0, "net_cents": 0,
                "completed_cents": 0, "refunded_payments": 0, "refunded_cents": 0}
        else:
            daily_entry = typed_row(
                daily_row, ints=("completed_payments", "completed_cents",
                                 "refunded_payments", "refunded_cents"),
                strs=("received_day",))
            daily_entry["net_cents"] = (as_int(daily_entry, "completed_cents")
                                        - as_int(daily_entry, "refunded_cents"))
        cumulative_net += as_int(daily_entry, "net_cents")
        daily_entry["cumulative_net_cents"] = cumulative_net
        daily_rows.append(daily_entry)
    peak_day = max(daily_rows, key=lambda r: as_int(r, "completed_cents"))
    return {
        "period": period_pair(daily_start, daily_end), "days": daily_rows,
        "active_days": sum(1 for r in daily_rows if as_int(r, "completed_payments")
                           or as_int(r, "refunded_payments")),
        "peak_day": peak_day["received_day"],
        "peak_completed_cents": as_int(peak_day, "completed_cents"),
        **common.totals_of(daily_rows, ("completed_cents", "refunded_cents", "net_cents")),
    }


def weekday_profile(conn: sqlite3.Connection, pday_start: date,
                    pday_end: date) -> Record:
    """Net cash received by weekday, refunded money kept apart.

    Weekend receipts that mostly refund are a different signal
    from weekday receipts that stick; completed and refunded ride
    side by side with the net they produce.
    """
    pday_bounds = period_bounds(pday_start, pday_end)
    pday_source = conn.execute(
        "SELECT CAST(strftime('%w', pw.received_at) AS INTEGER) AS weekday, COUNT(*) AS payments,"
        " COALESCE(SUM(pw.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(CASE WHEN pw.status = 'completed'"
        " THEN pw.amount_cents END), 0) AS completed_cents,"
        " COALESCE(SUM(CASE WHEN pw.status = 'refunded'"
        " THEN pw.amount_cents END), 0) AS refunded_cents,"
        " COUNT(DISTINCT pw.customer_id) AS customers,"
        " COUNT(DISTINCT pw.method) AS methods"
        " FROM payments pw WHERE pw.received_at >= ? AND pw.received_at < ?"
        " GROUP BY weekday", pday_bounds).fetchall()
    pday_found = {int(r["weekday"]): r for r in pday_source}
    pday_total = sum(int(r["payments"]) for r in pday_source)
    pday_rows: list[Record] = []
    for pday_number, pday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"),
                                    (6, "saturday"), (0, "sunday")):
        pday_row = pday_found.get(pday_number)
        if pday_row is None:
            pday_rows.append({
                "weekday": pday_label, "payments": 0, "completed_payments": 0,
                "completed_cents": 0, "refunded_cents": 0, "net_cents": 0,
                "customers": 0, "methods": 0, "share_permille": 0})
        else:
            pday_entry = typed_row(
                pday_row, ints=("payments", "completed_payments",
                                "completed_cents", "refunded_cents",
                                "customers", "methods"))
            pday_entry["weekday"] = pday_label
            pday_entry["net_cents"] = (as_int(pday_entry, "completed_cents")
                                       - as_int(pday_entry, "refunded_cents"))
            pday_entry["share_permille"] = permille_of(
                as_int(pday_entry, "payments"), pday_total)
            pday_rows.append(pday_entry)
    pday_busiest = max(pday_rows, key=lambda r: as_int(r, "payments"))
    return {
        "period": period_pair(pday_start, pday_end), "weekdays": pday_rows,
        "payments": pday_total, "busiest_weekday": pday_busiest["weekday"],
        **common.totals_of(pday_rows, ("completed_cents", "refunded_cents", "net_cents")),
    }
