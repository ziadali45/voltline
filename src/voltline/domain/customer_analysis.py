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


def account_status_mix(conn: sqlite3.Connection) -> Record:
    """Customer accounts by lifecycle status, credit exposure beside.

    Suspended and closed accounts should carry no fresh exposure;
    limit, balance and headroom per status show whether closure
    hygiene matches the money still owed. Email is never read.
    """
    cust_source = conn.execute(
        "SELECT cu.status AS status, COUNT(*) AS customers,"
        " COALESCE(SUM(cu.credit_limit_cents), 0) AS credit_limit_cents,"
        " COALESCE(SUM(cu.balance_cents), 0) AS balance_cents,"
        " COALESCE(SUM(cu.balance_cents > cu.credit_limit_cents), 0)"
        " AS over_limit,"
        " COALESCE(SUM((SELECT COUNT(*) FROM vehicles cv"
        " WHERE cv.customer_id = cu.id)), 0) AS vehicles,"
        " COALESCE(SUM((SELECT COUNT(*) FROM api_keys ck"
        " WHERE ck.customer_id = cu.id AND ck.status = 'active')), 0)"
        " AS active_api_keys"
        " FROM customers cu GROUP BY cu.status").fetchall()
    cust_found = {str(r["status"]): r for r in cust_source}
    cust_total = sum(int(r["customers"]) for r in cust_source)
    cust_rows: list[Record] = []
    for cust_label in ("active", "suspended", "closed"):
        cust_row = cust_found.get(cust_label)
        if cust_row is None:
            cust_rows.append({
                "status": cust_label, "customers": 0,
                "credit_limit_cents": 0, "balance_cents": 0,
                "headroom_cents": 0, "over_limit": 0, "vehicles": 0,
                "active_api_keys": 0, "share_permille": 0})
        else:
            cust_entry = typed_row(
                cust_row, ints=("customers", "credit_limit_cents",
                                "balance_cents", "over_limit", "vehicles",
                                "active_api_keys"), strs=("status",))
            cust_entry["headroom_cents"] = (
                as_int(cust_entry, "credit_limit_cents")
                - as_int(cust_entry, "balance_cents"))
            cust_entry["share_permille"] = permille_of(
                as_int(cust_entry, "customers"), cust_total)
            cust_rows.append(cust_entry)
    return {
        "statuses": cust_rows, "customers": cust_total,
        **common.totals_of(cust_rows, ("credit_limit_cents", "balance_cents",
                                       "headroom_cents", "over_limit",
                                       "vehicles", "active_api_keys")),
    }
