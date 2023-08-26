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
