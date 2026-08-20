"""Customer quality: dormancy, credit-limit advice, vehicle efficiency."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, bump, count_by, load, period_pair
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def dormancy_risk(
    conn: sqlite3.Connection, today: date, dormant_days: int = 90, limit: int = 20
) -> Record:
    """Active customers by days since last recorded activity.

    Activity is the latest completed session end, payment receipt or
    reservation start. Dormant means past the threshold, watch past
    half of it; customers with no activity are named separately and
    aged from joined_on when known. Closed accounts are excluded.
    """
    if dormant_days not in range(7, 731):
        raise ValidationError("dormant days must be 7 to 730", code="bad_dormant_days")
    common.validate_limit(limit, maximum=171)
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
        activity_stamps = [
            str(dormancy_row[key])
            for key in ("last_session_at", "last_payment_at", "last_reservation_at")
            if dormancy_row[key]
        ]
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
            joined_days = (today - date.fromisoformat(str(dormancy_row["joined_on"]))).days
        dormancy_entries.append(
            {
                "customer_id": dormancy_row["customer_id"],
                "customer_name": dormancy_row["customer_name"],
                "status": dormancy_row["status"],
                "joined_on": dormancy_row["joined_on"],
                "joined_days_ago": joined_days,
                "balance_cents": dormancy_row["balance_cents"],
                "last_session_at": dormancy_row["last_session_at"],
                "last_payment_at": dormancy_row["last_payment_at"],
                "last_reservation_at": dormancy_row["last_reservation_at"],
                "last_activity_at": last_activity,
                "days_since_activity": days_since,
                "tier": dormancy_tier,
            }
        )
    dormancy_entries.sort(
        key=lambda dormancy_entry: (
            dormancy_entry["days_since_activity"] is None,
            -(
                as_int(dormancy_entry, "days_since_activity")
                if dormancy_entry["days_since_activity"] is not None
                else 0
            ),
            as_int(dormancy_entry, "customer_id"),
        )
    )
    return {
        "as_of": today.isoformat(),
        "dormant_days": dormant_days,
        "customers_considered": len(dormancy_entries),
        "excluded_closed": int(closed_row["n"]),
        "tier_counts": count_by(
            (e["tier"] for e in dormancy_entries), ("dormant", "watch", "active", "no_activity")
        ),
        "customers": dormancy_entries[:limit],
        "limit": limit,
        "truncated": len(dormancy_entries) > limit,
        "basis": "latest activity",
    }


def credit_limit_recommendation(conn: sqlite3.Connection, customer_id: int) -> Record:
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
        (customer_id,) * 6,
    ).fetchone()
    credit_sessions = int(credit_row["completed_sessions"])
    average_session_cents_value = (
        round_ratio(int(credit_row["revenue_cents"]), credit_sessions) if credit_sessions else 0
    )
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
        recommended_limit = (
            min(recommended_limit, current_limit_value) if current_limit_value else 0
        )
    if recommended_limit > current_limit_value:
        credit_action = "increase"
    elif recommended_limit < current_limit_value:
        credit_action = "reduce_review"
    else:
        credit_action = "keep"
    return {
        "customer_id": customer_id,
        "customer_name": credit_customer["name"],
        "joined_on": credit_customer["joined_on"],
        "status": credit_customer["status"],
        "balance_cents": credit_balance,
        "current_limit_cents": current_limit_value,
        "utilisation_permille": (
            round_ratio(credit_balance * 1000, current_limit_value) if current_limit_value else 0
        ),
        "completed_sessions": credit_sessions,
        "revenue_cents": int(credit_row["revenue_cents"]),
        "average_session_cents": average_session_cents_value,
        "payments": int(credit_row["payments"]),
        "paid_cents": int(credit_row["paid_cents"]),
        "overdue_invoices": overdue_count,
        "outstanding_cents": int(credit_row["outstanding_cents"]),
        "target_headroom_cents": target_headroom,
        "recommended_limit_cents": recommended_limit,
        "action": credit_action,
        "basis": "20 average sessions, halved if overdue, rounded up to 1000",
    }


def vehicle_efficiency(
    conn: sqlite3.Connection, efficiency_start: date, efficiency_end: date, limit: int = 20
) -> Record:
    """Completed charging per vehicle: vehicle_energy, pace and plug use.

    Average power is total vehicle_energy over total plugged vehicle_duration.
    Acceptance use compares that pace with the vehicle's recorded
    maximum charge rate; vehicle_totals without one report null there
    rather than a guessed denominator.
    """
    common.validate_limit(limit, maximum=123)
    bounds = period_bounds(efficiency_start, efficiency_end)
    efficiency_rows = conn.execute(
        "SELECT charging.vehicle_id AS vehicle_id, vehicle.plate AS plate,"
        " vehicle.connector_standard AS connector_standard, vehicle.max_charge_kw AS max_kw,"
        " vehicle.battery_capacity_kwh AS battery_capacity_kwh,"
        " driver.id AS customer_id, driver.name AS customer_name,"
        " charging.started_at AS started_at, charging.ended_at AS ended_at,"
        " charging.energy_mwh AS energy_mwh,"
        " charging.amount_cents AS amount_cents,"
        " charging.idle_minutes AS idle_minutes"
        " FROM sessions charging JOIN vehicles vehicle"
        " ON vehicle.id = charging.vehicle_id"
        " JOIN customers driver ON driver.id = vehicle.customer_id WHERE"
        " charging.status = 'completed' AND charging.ended_at >= ?"
        " AND charging.ended_at < ? ORDER BY charging.vehicle_id, charging.id",
        bounds,
    ).fetchall()
    vehicle_totals: dict[int, Record] = {}
    for efficiency_row in efficiency_rows:
        vehicle_id = int(efficiency_row["vehicle_id"])
        vehicle_entry = vehicle_totals.setdefault(
            vehicle_id,
            {
                "vehicle_id": vehicle_id,
                "plate": efficiency_row["plate"],
                "connector_standard": efficiency_row["connector_standard"],
                "battery_capacity_kwh": efficiency_row["battery_capacity_kwh"],
                "max_charge_kw": efficiency_row["max_kw"],
                "customer_id": efficiency_row["customer_id"],
                "customer_name": efficiency_row["customer_name"],
                "sessions": 0,
                "energy_mwh": 0,
                "revenue_cents": 0,
                "duration_minutes": 0,
                "idle_minutes": 0,
            },
        )
        vehicle_duration = int(
            (
                parse_ts(str(efficiency_row["ended_at"]))
                - parse_ts(str(efficiency_row["started_at"]))
            ).total_seconds()
            // 60
        )
        bump(vehicle_entry, "sessions")
        bump(vehicle_entry, "energy_mwh", int(efficiency_row["energy_mwh"]))
        bump(vehicle_entry, "revenue_cents", int(efficiency_row["amount_cents"]))
        vehicle_entry["duration_minutes"] = (
            as_int(vehicle_entry, "duration_minutes") + vehicle_duration
        )
        bump(vehicle_entry, "idle_minutes", int(efficiency_row["idle_minutes"]))
    efficiency_ordered: list[Record] = []
    for vehicle_entry in vehicle_totals.values():
        vehicle_sessions = as_int(vehicle_entry, "sessions")
        vehicle_duration = as_int(vehicle_entry, "duration_minutes")
        vehicle_energy = as_int(vehicle_entry, "energy_mwh")
        average_power_milli_kw = (
            round_ratio(vehicle_energy * 60, vehicle_duration * 1000) if vehicle_duration else 0
        )
        max_charge_value = vehicle_entry["max_charge_kw"]
        efficiency_ordered.append(
            {
                **vehicle_entry,
                "average_session_energy_mwh": round_ratio(vehicle_energy, vehicle_sessions),
                "average_duration_milli_minutes": average_milli(vehicle_duration, vehicle_sessions),
                "average_power_milli_kw": average_power_milli_kw,
                "acceptance_use_permille": (
                    round_ratio(average_power_milli_kw, as_int(vehicle_entry, "max_charge_kw"))
                    if max_charge_value
                    else None
                ),
                "energy_per_battery_permille": (
                    round_ratio(
                        vehicle_energy, as_int(vehicle_entry, "battery_capacity_kwh") * 1000
                    )
                    if vehicle_entry["battery_capacity_kwh"]
                    else None
                ),
            }
        )
    efficiency_ordered.sort(
        key=lambda vehicle_entry: (
            -as_int(vehicle_entry, "energy_mwh"),
            as_int(vehicle_entry, "vehicle_id"),
        )
    )
    return {
        "period": period_pair(efficiency_start, efficiency_end),
        "vehicles": efficiency_ordered[:limit],
        "vehicle_count": len(efficiency_ordered),
        **common.totals_of(efficiency_ordered, ("sessions", "energy_mwh")),
        "revenue_cents": sum(
            as_int(vehicle_entry, "revenue_cents") for vehicle_entry in efficiency_ordered
        ),
        "limit": limit,
        "truncated": len(efficiency_ordered) > limit,
        "basis": "ended_at in period",
    }
