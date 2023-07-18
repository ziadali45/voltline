"""Invoice read models: aging, allocation, credit and dunning.

Money stays integer cents and every preview is read-only: allocation
and credit-note calculations show exactly what a later write would do
without moving a balance, so operators can quote figures safely.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, require_positive_cents, validate_limit
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record

_AGING_ORDER = ("current", "1_30", "31_60", "61_90", "over_90", "no_due_date")


def invoice_aging(conn: sqlite3.Connection, today: date) -> Record:
    """Open invoices bucketed by days past due, aggregated in SQL.

    Draft invoices are not yet owed and paid/void rows are history.
    Outstanding is total minus paid, so a part-paid invoice ages only
    on the money still missing.
    """
    stamp = today.isoformat()
    rows = conn.execute(
        "SELECT CASE WHEN due_on IS NULL THEN 'no_due_date'"
        " WHEN julianday(?) - julianday(due_on) <= 0 THEN 'current'"
        " WHEN julianday(?) - julianday(due_on) <= 30 THEN '1_30'"
        " WHEN julianday(?) - julianday(due_on) <= 60 THEN '31_60'"
        " WHEN julianday(?) - julianday(due_on) <= 90 THEN '61_90'"
        " ELSE 'over_90' END AS bucket, COUNT(*) AS invoices,"
        " COALESCE(SUM(total_cents - paid_cents), 0) AS outstanding_cents,"
        " COALESCE(SUM(total_cents), 0) AS total_cents,"
        " COALESCE(SUM(paid_cents), 0) AS paid_cents, MIN(due_on) AS oldest_due_on"
        " FROM invoices WHERE status IN ('issued', 'overdue')"
        " GROUP BY bucket",
        (stamp, stamp, stamp, stamp)).fetchall()
    found = {str(row["bucket"]): dict(row) for row in rows}
    buckets = [found.get(label, {"bucket": label, "invoices": 0,
                                  "outstanding_cents": 0, "total_cents": 0,
                                  "paid_cents": 0, "oldest_due_on": None})
               for label in _AGING_ORDER]
    overdue = [row for row in buckets
               if row["bucket"] not in ("current", "no_due_date")]
    return {
        "as_of": stamp,
        "open_invoices": sum(as_int(row, "invoices") for row in buckets),
        "outstanding_cents": sum(as_int(row, "outstanding_cents") for row in buckets),
        "overdue_invoices": sum(as_int(row, "invoices") for row in overdue),
        "overdue_cents": sum(as_int(row, "outstanding_cents") for row in overdue),
        "buckets": buckets,
    }
