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
