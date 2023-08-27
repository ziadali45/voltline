"""Customer quality: dormancy, credit-limit advice, vehicle efficiency."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def dormancy_risk(conn: sqlite3.Connection, today: date,
                  dormant_days: int = 90, limit: int = 20) -> Record:
    """Active customers by days since last recorded activity.

    Activity is the latest completed session end, payment receipt or
    reservation start. Dormant means past the threshold, watch past
    half of it; customers with no activity are named separately and
    aged from joined_on when known. Closed accounts are excluded.
    """
    if dormant_days not in range(7, 731):
        raise ValidationError(
            "dormant days must be 7 to 730", code="bad_dormant_days")
    validate_limit(limit, maximum=171)
    dormancy_rows = conn.execute(
        "SELECT cu.id AS customer_id, cu.name AS customer_name, cu.status AS status,"
        " cu.joined_on AS joined_on,"
        " cu.balance_cents AS balance_cents,"
        " (SELECT MAX(ended_at) FROM sessions"
        "   WHERE customer_id = cu.id AND status = 'completed')"
        "   AS last_session_at,"
        " (SELECT MAX(received_at) FROM payments WHERE customer_id = cu.id)"
        "   AS last_payment_at,"
        " (SELECT MAX(starts_at) FROM reservations WHERE customer_id = cu.id)"
        "   AS last_reservation_at"
        " FROM customers cu WHERE cu.status != 'closed' ORDER BY cu.id"
    ).fetchall()
    closed_row = conn.execute(
        "SELECT COUNT(*) AS n FROM customers WHERE status = 'closed'"
    ).fetchone()
    dormancy_entries: list[Record] = []
    for dormancy_row in dormancy_rows:
        activity_stamps = [str(dormancy_row[key]) for key in
                  ("last_session_at", "last_payment_at", "last_reservation_at")
                  if dormancy_row[key]]
        last_activity = max(activity_stamps) if activity_stamps else None
        if last_activity:
            days_since = (today - parse_ts(last_activity).date()).days
            if days_since >= dormant_days:
                dormancy_tier = "dormant"
            elif days_since * 2 >= dormant_days:
                dormancy_tier = "watch"
            else:
                dormancy_tier = "active"
        else:
            days_since = None
            dormancy_tier = "no_activity"
        joined_days = None
        if dormancy_row["joined_on"]:
            joined_days = (today - date.fromisoformat(
                str(dormancy_row["joined_on"]))).days
        dormancy_entries.append({
            "customer_id": dormancy_row["customer_id"],
            "customer_name": dormancy_row["customer_name"], "status": dormancy_row["status"],
            "joined_on": dormancy_row["joined_on"], "joined_days_ago": joined_days,
            "balance_cents": dormancy_row["balance_cents"],
            "last_session_at": dormancy_row["last_session_at"],
            "last_payment_at": dormancy_row["last_payment_at"],
            "last_reservation_at": dormancy_row["last_reservation_at"],
            "last_activity_at": last_activity,
            "days_since_activity": days_since, "tier": dormancy_tier})
    dormancy_entries.sort(key=lambda dormancy_entry: (
        dormancy_entry["days_since_activity"] is None,
        -(as_int(dormancy_entry, "days_since_activity")
          if dormancy_entry["days_since_activity"] is not None else 0),
        as_int(dormancy_entry, "customer_id")))
    return {
        "as_of": today.isoformat(), "dormant_days": dormant_days,
        "customers_considered": len(dormancy_entries),
        "excluded_closed": int(closed_row["n"]),
        "tier_counts": {t: sum(1 for e in dormancy_entries if e["tier"] == t)
                        for t in ("dormant", "watch", "active", "no_activity")},
        "customers": dormancy_entries[:limit], "limit": limit,
        "truncated": len(dormancy_entries) > limit, "basis": "latest activity",
    }


def credit_limit_recommendation(conn: sqlite3.Connection,
                                customer_id: int) -> Record:
    """A stated-heuristic credit limit for one customer.

    Target headroom is twenty average completed credit_sessions, rounded up
    to the nearest 1000 cents, halved while an invoice is overdue.
    The recommendation never drops below the current credit_balance plus
    one average session, and a suspended account is capped at its
    current limit. Action is increase, keep or reduce-review.
    """
    credit_customer = load(conn, "customer", customer_id)
    credit_row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM sessions WHERE customer_id = ?"
        "   AND status = 'completed') AS completed_sessions,"
        " (SELECT COALESCE(SUM(amount_cents), 0) FROM sessions WHERE customer_id = ?"
        "   AND status = 'completed') AS revenue_cents,"
        " (SELECT COUNT(*) FROM payments WHERE customer_id = ? AND status = 'completed')"
        "   AS payments,"
        " (SELECT COALESCE(SUM(amount_cents), 0) FROM payments WHERE customer_id = ?"
        "   AND status = 'completed') AS paid_cents,"
        " (SELECT COUNT(*) FROM invoices WHERE customer_id = ? AND status = 'overdue')"
        "   AS overdue,"
        " (SELECT COALESCE(SUM(total_cents - paid_cents), 0) FROM invoices WHERE customer_id = ?"
        "   AND status IN ('issued', 'overdue')) AS outstanding_cents",
        (customer_id,) * 6).fetchone()
    credit_sessions = int(credit_row["completed_sessions"])
    average_session_cents_value = (round_ratio(int(credit_row["revenue_cents"]), credit_sessions)
                       if credit_sessions else 0)
    target_headroom = average_session_cents_value * 20
    overdue_count = int(credit_row["overdue"])
    if overdue_count:
        target_headroom = round_ratio(target_headroom, 2)
    credit_balance = as_int(credit_customer, "balance_cents")
    current_limit_value = as_int(credit_customer, "credit_limit_cents")
    limit_floor = credit_balance + average_session_cents_value
    recommended_limit = max(target_headroom, limit_floor, 1000)
    recommended_limit = ((recommended_limit + 999) // 1000) * 1000
    if credit_customer["status"] == "suspended":
        recommended_limit = (min(recommended_limit, current_limit_value)
                             if current_limit_value else 0)
    if recommended_limit > current_limit_value:
        credit_action = "increase"
    elif recommended_limit < current_limit_value:
        credit_action = "reduce_review"
    else:
        credit_action = "keep"
    return {
        "customer_id": customer_id, "customer_name": credit_customer["name"],
        "joined_on": credit_customer["joined_on"], "status": credit_customer["status"],
        "balance_cents": credit_balance,
        "current_limit_cents": current_limit_value,
        "utilisation_permille": (round_ratio(credit_balance * 1000, current_limit_value)
                                 if current_limit_value else 0),
        "completed_sessions": credit_sessions,
        "revenue_cents": int(credit_row["revenue_cents"]),
        "average_session_cents": average_session_cents_value,
        "payments": int(credit_row["payments"]),
        "paid_cents": int(credit_row["paid_cents"]),
        "overdue_invoices": overdue_count,
        "outstanding_cents": int(credit_row["outstanding_cents"]),
        "target_headroom_cents": target_headroom,
        "recommended_limit_cents": recommended_limit, "action": credit_action,
        "basis": "20 average sessions, halved if overdue, rounded up to 1000",
    }
