"""Customer analysis: credit headroom, spend tiers, cadence, fleet.

Read models over customers, their charging, vehicles and API keys.
Balances are what customers owe; credit headroom is limit minus
balance and can go negative, which is reported rather than clamped
because over-limit accounts are exactly the point.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, typed_row, validate_limit
from voltline.store import Record


def credit_headroom(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Credit utilisation per customer, tightest headroom first.

    Suspended and closed accounts stay visible: a closed account
    still owing money is a collections problem, not a footnote.
    """
    validate_limit(limit, maximum=283)
    headroom_source = conn.execute(
        "SELECT hc.id AS customer_id, hc.name AS customer_name,"
        " hc.status AS status, hc.credit_limit_cents AS credit_limit_cents,"
        " hc.balance_cents AS balance_cents,"
        " (SELECT COUNT(*) FROM invoices hi WHERE hi.customer_id = hc.id"
        " AND hi.status IN ('issued', 'overdue')) AS open_invoices,"
        " (SELECT COALESCE(SUM(hi.total_cents - hi.paid_cents), 0)"
        " FROM invoices hi WHERE hi.customer_id = hc.id"
        " AND hi.status IN ('issued', 'overdue')) AS outstanding_cents"
        " FROM customers hc"
        " ORDER BY (hc.credit_limit_cents - hc.balance_cents), hc.id").fetchall()
    headroom_rows: list[Record] = []
    for row in headroom_source[:limit]:
        entry = typed_row(row, ints=("customer_id", "credit_limit_cents",
                                     "balance_cents", "open_invoices",
                                     "outstanding_cents"),
                          strs=("customer_name", "status"))
        credit_limit = as_int(entry, "credit_limit_cents")
        entry["headroom_cents"] = credit_limit - as_int(entry, "balance_cents")
        entry["utilisation_permille"] = permille_of(
            as_int(entry, "balance_cents"), credit_limit)
        entry["over_limit"] = as_int(entry, "balance_cents") > credit_limit
        headroom_rows.append(entry)
    return {
        "customers": headroom_rows, "customer_total": len(headroom_source),
        "truncated": len(headroom_source) > limit, "limit": limit,
        "over_limit_customers": sum(1 for r in headroom_rows if r["over_limit"]),
        "balance_cents": sum(as_int(r, "balance_cents") for r in headroom_rows),
        "outstanding_cents": sum(as_int(r, "outstanding_cents") for r in headroom_rows),
    }
