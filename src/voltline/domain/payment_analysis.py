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
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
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
