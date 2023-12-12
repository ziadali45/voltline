"""Customer analysis: credit headroom, spend tiers, cadence, fleet.

Read models over customers, their charging, vehicles and API keys.
Balances are what customers owe; credit headroom is limit minus
balance and can go negative, which is reported rather than clamped
because over-limit accounts are exactly the point.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def credit_headroom(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Credit utilisation per customer, tightest headroom first.

    Suspended and closed accounts stay visible: a closed account
    still owing money is a collections problem, not a footnote.
    """
    common.validate_limit(limit, maximum=283)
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
        **common.totals_of(headroom_rows, ("balance_cents", "outstanding_cents")),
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


def session_cadence(conn: sqlite3.Connection, cadence_start: date,
                    cadence_end: date, *, limit: int = 20) -> Record:
    """Charging rhythm per customer: active days and session pace.

    Pace divides sessions by distinct charging days, so a customer
    who charges twice every Saturday reads differently from one who
    charges once on fourteen days.
    """
    common.validate_limit(limit, maximum=293)
    cadence_window = period_bounds(cadence_start, cadence_end)
    cadence_source = conn.execute(
        "SELECT kc.id AS customer_id, kc.name AS customer_name,"
        " COUNT(ks.id) AS sessions,"
        " COUNT(DISTINCT substr(ks.started_at, 1, 10)) AS active_days,"
        " COALESCE(SUM(ks.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ks.amount_cents), 0) AS spend_cents,"
        " COALESCE(SUM(ks.idle_minutes), 0) AS idle_minutes,"
        " MIN(ks.started_at) AS first_session_at,"
        " MAX(ks.started_at) AS last_session_at"
        " FROM customers kc JOIN sessions ks ON ks.customer_id = kc.id"
        " AND ks.status = 'completed' AND ks.started_at >= ?"
        " AND ks.started_at < ?"
        " GROUP BY kc.id, kc.name ORDER BY sessions DESC, kc.id",
        cadence_window).fetchall()
    cadence_rows: list[Record] = []
    for row in cadence_source[:limit]:
        entry = typed_row(row, ints=("customer_id", "sessions", "active_days",
                                     "energy_mwh", "spend_cents",
                                     "idle_minutes"), strs=("customer_name",))
        entry["first_session_at"] = row["first_session_at"]
        entry["last_session_at"] = row["last_session_at"]
        entry["sessions_per_active_day_milli"] = average_milli(
            as_int(entry, "sessions"), as_int(entry, "active_days"))
        entry["average_energy_milli_mwh"] = average_milli(as_int(entry, "energy_mwh"),
                                                          as_int(entry, "sessions"))
        cadence_rows.append(entry)
    return {
        "period": period_pair(cadence_start, cadence_end),
        "customers": cadence_rows, "customer_total": len(cadence_source),
        "truncated": len(cadence_source) > limit,
        **common.totals_of(cadence_rows, ("sessions", "spend_cents")),
    }


def fleet_mix(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Registered vehicles by connector standard and battery size.

    Battery bands are under 40, 40-70, 70-100 and 100-plus kWh.
    Standards with vehicles but no installed connectors still appear
    through the vehicle side; connector counts come from a separate
    grouped query merged in Python, never a per-row lookup.
    """
    common.validate_limit(limit, maximum=307)
    vehicle_rows = conn.execute(
        "SELECT connector_standard AS standard, COUNT(*) AS vehicles,"
        " COUNT(DISTINCT customer_id) AS owners,"
        " COALESCE(SUM(battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(battery_capacity_kwh < 40), 0) AS under_40kwh,"
        " COALESCE(SUM(battery_capacity_kwh >= 40"
        " AND battery_capacity_kwh < 70), 0) AS from_40_to_70kwh,"
        " COALESCE(SUM(battery_capacity_kwh >= 70"
        " AND battery_capacity_kwh < 100), 0) AS from_70_to_100kwh,"
        " COALESCE(SUM(battery_capacity_kwh >= 100), 0) AS over_100kwh,"
        " COALESCE(MAX(max_charge_kw), 0) AS fastest_charge_kw"
        " FROM vehicles GROUP BY connector_standard"
        " ORDER BY vehicles DESC, connector_standard").fetchall()
    plug_rows = conn.execute(
        "SELECT standard AS plug_standard, COUNT(*) AS connectors"
        " FROM connectors GROUP BY standard").fetchall()
    plug_counts = {str(r["plug_standard"]): int(r["connectors"]) for r in plug_rows}
    fleet_rows: list[Record] = []
    for row in vehicle_rows[:limit]:
        entry = typed_row(row, ints=("vehicles", "owners",
                                     "battery_kwh_total", "under_40kwh",
                                     "from_40_to_70kwh", "from_70_to_100kwh",
                                     "over_100kwh", "fastest_charge_kw"),
                          strs=("standard",))
        entry["connectors"] = plug_counts.get(str(entry["standard"]), 0)
        entry["vehicles_per_connector_milli"] = average_milli(
            as_int(entry, "vehicles"),
            as_int(entry, "connectors")) if entry["connectors"] else 0
        entry["average_battery_milli_kwh"] = average_milli(
            as_int(entry, "battery_kwh_total"), as_int(entry, "vehicles"))
        fleet_rows.append(entry)
    return {
        "standards": fleet_rows, "standard_total": len(vehicle_rows),
        "vehicles": sum(as_int(r, "vehicles") for r in fleet_rows),
        "owners": sum(as_int(r, "owners") for r in fleet_rows), "limit": limit,
    }


def api_key_posture(conn: sqlite3.Connection, today: date) -> Record:
    """API key estate by status, scope and expiry horizon.

    Key hashes and prefixes never leave the store: this report
    counts keys and scopes only. Active keys expiring within 30
    days are named by count so rotation can be planned.
    """
    posture_source = conn.execute(
        "SELECT ak.status AS status, COUNT(*) AS keys,"
        " COUNT(DISTINCT ak.customer_id) AS customers,"
        " COALESCE(SUM(ak.scopes LIKE '%read%'), 0) AS read_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%charge%'), 0) AS charge_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(ak.expires_at IS NULL), 0) AS never_expires,"
        " COALESCE(SUM(ak.expires_at IS NOT NULL"
        " AND substr(ak.expires_at, 1, 10) < ?), 0) AS expired_by_date,"
        " COALESCE(SUM(ak.last_used_at IS NULL), 0) AS never_used"
        " FROM api_keys ak GROUP BY ak.status ORDER BY ak.status",
        (today.isoformat(),)).fetchall()
    horizon = conn.execute(
        "SELECT COUNT(*) AS expiring_30d FROM api_keys"
        " WHERE status = 'active' AND expires_at IS NOT NULL"
        " AND substr(expires_at, 1, 10) >= ?"
        " AND substr(expires_at, 1, 10) <= date(?, '+30 days')",
        (today.isoformat(), today.isoformat())).fetchone()
    posture_rows: list[Record] = []
    for row in posture_source:
        entry = typed_row(row, ints=("keys", "customers", "read_keys",
                                     "charge_keys", "admin_keys",
                                     "never_expires", "expired_by_date",
                                     "never_used"), strs=("status",))
        posture_rows.append(entry)
    for label in ("active", "revoked", "expired"):
        if all(r["status"] != label for r in posture_rows):
            posture_rows.append({
                "status": label, "keys": 0, "customers": 0, "read_keys": 0,
                "charge_keys": 0, "admin_keys": 0, "never_expires": 0,
                "expired_by_date": 0, "never_used": 0})
    return {
        "today": today.isoformat(), "statuses": posture_rows,
        "keys": sum(as_int(r, "keys") for r in posture_rows),
        "active_keys": sum(as_int(r, "keys") for r in posture_rows
                           if r["status"] == "active"),
        "expiring_within_30d": int(horizon["expiring_30d"]),
        "never_used": sum(as_int(r, "never_used") for r in posture_rows),
    }


def balance_bands(conn: sqlite3.Connection) -> Record:
    """Customers by balance against their credit limit.

    Over-limit is its own band, including balance owed on a zero
    limit: folding those into a utilisation percentage would need
    a division the data does not support. In-credit means balance
    at or below zero.
    """
    balance_source = conn.execute(
        "SELECT CASE WHEN bc.balance_cents <= 0 THEN 'in_credit'"
        " WHEN bc.credit_limit_cents = 0 THEN 'over_limit'"
        " WHEN bc.balance_cents * 2 < bc.credit_limit_cents THEN 'under_half'"
        " WHEN bc.balance_cents <= bc.credit_limit_cents THEN 'half_to_limit'"
        " ELSE 'over_limit' END AS balance_band, COUNT(*) AS customers,"
        " COALESCE(SUM(bc.balance_cents), 0) AS balance_cents,"
        " COALESCE(SUM(bc.credit_limit_cents), 0) AS credit_limit_cents,"
        " COALESCE(SUM(bc.status = 'suspended'), 0) AS suspended"
        " FROM customers bc GROUP BY balance_band").fetchall()
    balance_found = {str(r["balance_band"]): r for r in balance_source}
    balance_total = sum(int(r["customers"]) for r in balance_source)
    balance_entries: list[Record] = []
    for balance_label in ("in_credit", "under_half", "half_to_limit", "over_limit"):
        balance_row = balance_found.get(balance_label)
        if balance_row is None:
            balance_entries.append({
                "balance_band": balance_label, "customers": 0, "balance_cents": 0,
                "credit_limit_cents": 0, "suspended": 0, "share_permille": 0,
                "average_balance_milli_cents": 0})
        else:
            balance_entry = typed_row(
                balance_row, ints=("customers", "balance_cents",
                                   "credit_limit_cents", "suspended"),
                strs=("balance_band",))
            balance_customers = as_int(balance_entry, "customers")
            balance_entry["share_permille"] = permille_of(
                balance_customers, balance_total)
            balance_entry["average_balance_milli_cents"] = average_milli(
                as_int(balance_entry, "balance_cents"), balance_customers)
            balance_entries.append(balance_entry)
    return {
        "bands": balance_entries, "customers": balance_total,
        **common.totals_of(balance_entries, ("balance_cents", "credit_limit_cents",
                                          "suspended")),
    }


def api_key_expiry(conn: sqlite3.Connection, today: date) -> Record:
    """Active API keys by time left before expiry, stale named apart.

    A key still marked active past its expiry date is a sweep that
    has not run; it gets its own band instead of inflating the
    within-a-week count. Hashes and prefixes never render.
    """
    expiry_stamp = today.isoformat()
    expiry_source = conn.execute(
        "SELECT CASE WHEN ak.expires_at IS NULL THEN 'no_expiry'"
        " WHEN substr(ak.expires_at, 1, 10) < ? THEN 'past_expiry'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+7 days')"
        " THEN 'within_7_days'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+30 days')"
        " THEN '8_to_30_days'"
        " WHEN substr(ak.expires_at, 1, 10) <= date(?, '+90 days')"
        " THEN '31_to_90_days' ELSE 'over_90_days' END AS expiry_band,"
        " COUNT(*) AS keys, COUNT(DISTINCT ak.customer_id) AS customers,"
        " COALESCE(SUM(ak.last_used_at IS NOT NULL), 0) AS used_keys,"
        " COALESCE(SUM(ak.scopes LIKE '%admin%'), 0) AS admin_keys"
        " FROM api_keys ak WHERE ak.status = 'active' GROUP BY expiry_band",
        (expiry_stamp, expiry_stamp, expiry_stamp, expiry_stamp)).fetchall()
    status_row = conn.execute(
        "SELECT COALESCE(SUM(ak2.status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(ak2.status = 'expired'), 0) AS expired"
        " FROM api_keys ak2").fetchone()
    expiry_found = {str(r["expiry_band"]): r for r in expiry_source}
    expiry_total = sum(int(r["keys"]) for r in expiry_source)
    expiry_entries: list[Record] = []
    for expiry_label in ("past_expiry", "within_7_days", "8_to_30_days",
                         "31_to_90_days", "over_90_days", "no_expiry"):
        expiry_row = expiry_found.get(expiry_label)
        if expiry_row is None:
            expiry_entries.append({
                "expiry_band": expiry_label, "keys": 0, "customers": 0,
                "used_keys": 0, "admin_keys": 0, "share_permille": 0})
        else:
            expiry_entry = typed_row(
                expiry_row, ints=("keys", "customers", "used_keys", "admin_keys"),
                strs=("expiry_band",))
            expiry_entry["share_permille"] = permille_of(
                as_int(expiry_entry, "keys"), expiry_total)
            expiry_entries.append(expiry_entry)
    return {
        "as_of": expiry_stamp, "bands": expiry_entries,
        "active_keys": expiry_total,
        "revoked_keys": int(status_row["revoked"]),
        "expired_keys": int(status_row["expired"]),
        "admin_keys": sum(as_int(r, "admin_keys") for r in expiry_entries),
    }
