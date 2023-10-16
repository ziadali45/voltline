"""Customer analysis: credit headroom, spend tiers, cadence, fleet.

Read models over customers, their charging, vehicles and API keys.
Balances are what customers owe; credit headroom is limit minus
balance and can go negative, which is reported rather than clamped
because over-limit accounts are exactly the point.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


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


def spend_tiers(conn: sqlite3.Connection, tier_start: date,
                tier_end: date) -> Record:
    """Customers by completed charging spend in the period.

    Tiers are no spend, under 50, 50-200 and 200-plus major units.
    Registered customers who never charged stay in the first tier:
    dormancy measured against the whole base, not just actives.
    """
    tier_window = period_bounds(tier_start, tier_end)
    rows = conn.execute(
        "SELECT CASE WHEN spend = 0 THEN 'no_spend'"
        " WHEN spend < 5000 THEN 'under_50'"
        " WHEN spend < 20000 THEN '50_to_200' ELSE '200_plus' END AS tier,"
        " COUNT(*) AS customers, COALESCE(SUM(spend), 0) AS spend_cents,"
        " COALESCE(SUM(sessions), 0) AS sessions,"
        " COALESCE(SUM(energy_mwh), 0) AS energy_mwh FROM ("
        " SELECT tc.id AS customer_id,"
        " COALESCE(SUM(ts.amount_cents), 0) AS spend,"
        " COUNT(ts.id) AS sessions,"
        " COALESCE(SUM(ts.energy_mwh), 0) AS energy_mwh"
        " FROM customers tc LEFT JOIN sessions ts ON ts.customer_id = tc.id"
        " AND ts.status = 'completed' AND ts.started_at >= ?"
        " AND ts.started_at < ? GROUP BY tc.id) GROUP BY tier",
        tier_window).fetchall()
    found = {str(r["tier"]): dict(r) for r in rows}
    total_customers = sum(as_int(r, "customers") for r in found.values())
    tier_rows: list[Record] = []
    for label in ("no_spend", "under_50", "50_to_200", "200_plus"):
        cell = found.get(label, {"customers": 0, "spend_cents": 0,
                                 "sessions": 0, "energy_mwh": 0})
        tier_rows.append({
            "tier": label, "customers": as_int(cell, "customers"),
            "spend_cents": as_int(cell, "spend_cents"), "sessions": as_int(cell, "sessions"),
            "energy_mwh": as_int(cell, "energy_mwh"), "live": as_int(cell, "customers") > 0,
            "customer_share_permille": permille_of(
                as_int(cell, "customers"), total_customers),
            "average_spend_milli_cents": average_milli(
                as_int(cell, "spend_cents"),
                as_int(cell, "customers")) if cell["customers"] else 0})
    return {
        "period": period_pair(tier_start, tier_end), "tiers": tier_rows,
        "customers": total_customers,
        "spend_cents": sum(as_int(r, "spend_cents") for r in tier_rows),
        "active_customers": total_customers - as_int(tier_rows[0], "customers"),
    }
