"""Vehicle analysis: fleet shape, capability and use.

Read models over registered vehicles and the completed sessions
that named them. Plates are identifiers, not analytics: reports
key vehicles by id, make and model, and never render the plate.
Sessions without a vehicle stay out of vehicle totals and are
counted apart where the gap matters.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def standard_mix(conn: sqlite3.Connection, std_start: date, std_end: date) -> Record:
    """Registered vehicles and their charging by connector standard.

    The estate counts every vehicle; sessions and energy count only
    completed sessions in the period that named a vehicle, so the
    mix shows both what is registered and what actually plugs in.
    """
    std_bounds = period_bounds(std_start, std_end)
    std_source = conn.execute(
        "SELECT COALESCE(vs.connector_standard, 'unknown') AS standard,"
        " COUNT(DISTINCT vs.id) AS vehicles,"
        " COUNT(DISTINCT vs.customer_id) AS customers,"
        " COALESCE(SUM(vs.battery_capacity_kwh), 0) AS battery_kwh,"
        " COALESCE(SUM(vs.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(vsess.id) AS sessions,"
        " COALESCE(SUM(vsess.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vsess.amount_cents), 0) AS revenue_cents"
        " FROM vehicles vs LEFT JOIN sessions vsess"
        " ON vsess.vehicle_id = vs.id AND vsess.status = 'completed'"
        " AND vsess.ended_at >= ? AND vsess.ended_at < ?"
        " GROUP BY standard ORDER BY vehicles DESC, standard", std_bounds).fetchall()
    std_rows: list[Record] = []
    vehicle_total = sum(int(r["vehicles"]) for r in std_source)
    for std_row in std_source:
        std_entry = typed_row(
            std_row, ints=("vehicles", "customers", "battery_kwh",
                           "max_charge_kw_total", "sessions", "energy_mwh",
                           "revenue_cents"), strs=("standard",))
        std_vehicles = as_int(std_entry, "vehicles")
        std_entry["share_permille"] = permille_of(std_vehicles, vehicle_total)
        std_entry["average_battery_milli_kwh"] = average_milli(
            as_int(std_entry, "battery_kwh"), std_vehicles)
        std_entry["average_max_charge_milli_kw"] = average_milli(
            as_int(std_entry, "max_charge_kw_total"), std_vehicles)
        std_rows.append(std_entry)
    return {
        "period": period_pair(std_start, std_end), "standards": std_rows,
        **common.totals_of(std_rows, ("vehicles", "sessions", "energy_mwh",
                                      "revenue_cents")),
    }


def capacity_bands(conn: sqlite3.Connection, cap_start: date, cap_end: date) -> Record:
    """Vehicles by battery capacity band with period charging.

    Unknown capacity is its own band: a vehicle registered without
    a battery size cannot be planned around, and folding it into
    the smallest band would invent a fact about the fleet.
    """
    cap_bounds = period_bounds(cap_start, cap_end)
    cap_source = conn.execute(
        "SELECT CASE WHEN vc.battery_capacity_kwh IS NULL THEN 'unknown'"
        " WHEN vc.battery_capacity_kwh < 40 THEN 'under_40'"
        " WHEN vc.battery_capacity_kwh < 60 THEN '40_to_59'"
        " WHEN vc.battery_capacity_kwh < 80 THEN '60_to_79'"
        " ELSE '80_plus' END AS capacity_band,"
        " COUNT(DISTINCT vc.id) AS vehicles,"
        " COUNT(DISTINCT vc.customer_id) AS customers,"
        " COALESCE(SUM(vc.battery_capacity_kwh), 0) AS battery_kwh,"
        " COALESCE(SUM(vc.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(csess.id) AS sessions,"
        " COALESCE(SUM(csess.energy_mwh), 0) AS energy_mwh"
        " FROM vehicles vc LEFT JOIN sessions csess"
        " ON csess.vehicle_id = vc.id AND csess.status = 'completed'"
        " AND csess.ended_at >= ? AND csess.ended_at < ?"
        " GROUP BY capacity_band", cap_bounds).fetchall()
    cap_found = {str(r["capacity_band"]): r for r in cap_source}
    cap_vehicle_total = sum(int(r["vehicles"]) for r in cap_source)
    capacity_rows: list[Record] = []
    for cap_label in ("unknown", "under_40", "40_to_59", "60_to_79", "80_plus"):
        cap_row = cap_found.get(cap_label)
        if cap_row is None:
            capacity_rows.append({
                "capacity_band": cap_label, "vehicles": 0, "customers": 0,
                "battery_kwh": 0, "sessions": 0, "energy_mwh": 0, "share_permille": 0,
                "average_max_charge_milli_kw": 0, "energy_per_vehicle_mwh": 0})
        else:
            cap_entry = typed_row(
                cap_row, ints=("vehicles", "customers", "battery_kwh",
                               "max_charge_kw_total", "sessions", "energy_mwh"),
                strs=("capacity_band",))
            cap_vehicles = as_int(cap_entry, "vehicles")
            cap_entry["share_permille"] = permille_of(cap_vehicles, cap_vehicle_total)
            cap_entry["average_max_charge_milli_kw"] = average_milli(
                as_int(cap_entry, "max_charge_kw_total"), cap_vehicles)
            cap_entry["energy_per_vehicle_mwh"] = round_ratio(
                as_int(cap_entry, "energy_mwh"), cap_vehicles)
            del cap_entry["max_charge_kw_total"]
            capacity_rows.append(cap_entry)
    return {
        "period": period_pair(cap_start, cap_end), "bands": capacity_rows,
        **common.totals_of(capacity_rows, ("vehicles", "battery_kwh", "sessions",
                                      "energy_mwh")),
    }


def customer_fleet(conn: sqlite3.Connection, fleet_start: date,
                   fleet_end: date, *, limit: int = 20) -> Record:
    """Registered fleet per customer beside period vehicle charging.

    Vehicle aggregates and session aggregates are rolled up in
    separate CTEs before joining, so a customer with three vehicles
    and ten sessions does not get battery capacity counted ten
    times. Customers with no vehicle stay listed at zero.
    """
    common.validate_limit(limit, 431)
    fleet_bounds = period_bounds(fleet_start, fleet_end)
    fleet_source = conn.execute(
        "WITH fleet_agg AS ("
        " SELECT fv.customer_id AS customer_id, COUNT(*) AS vehicles,"
        " COUNT(DISTINCT fv.connector_standard) AS standards,"
        " COALESCE(SUM(fv.battery_capacity_kwh), 0) AS battery_kwh,"
        " COALESCE(MAX(fv.max_charge_kw), 0) AS peak_charge_kw"
        " FROM vehicles fv GROUP BY fv.customer_id),"
        " fleet_sessions AS ("
        " SELECT fveh.customer_id AS customer_id, COUNT(*) AS sessions,"
        " COALESCE(SUM(fsess.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(fsess.amount_cents), 0) AS revenue_cents"
        " FROM sessions fsess JOIN vehicles fveh ON fveh.id = fsess.vehicle_id"
        " WHERE fsess.status = 'completed'"
        " AND fsess.ended_at >= ? AND fsess.ended_at < ?"
        " GROUP BY fveh.customer_id)"
        " SELECT fc.id AS customer_id, fc.name AS customer_name,"
        " COALESCE(fleet_agg.vehicles, 0) AS vehicles,"
        " COALESCE(fleet_agg.standards, 0) AS standards,"
        " COALESCE(fleet_agg.battery_kwh, 0) AS battery_kwh,"
        " COALESCE(fleet_agg.peak_charge_kw, 0) AS peak_charge_kw,"
        " COALESCE(fleet_sessions.sessions, 0) AS sessions,"
        " COALESCE(fleet_sessions.energy_mwh, 0) AS energy_mwh,"
        " COALESCE(fleet_sessions.revenue_cents, 0) AS revenue_cents"
        " FROM customers fc"
        " LEFT JOIN fleet_agg ON fleet_agg.customer_id = fc.id"
        " LEFT JOIN fleet_sessions ON fleet_sessions.customer_id = fc.id"
        " ORDER BY vehicles DESC, energy_mwh DESC, fc.id", fleet_bounds).fetchall()
    fleet_entries: list[Record] = []
    for fleet_row in fleet_source[:limit]:
        fleet_entry = typed_row(
            fleet_row, ints=("customer_id", "vehicles", "standards", "battery_kwh",
                             "peak_charge_kw", "sessions", "energy_mwh",
                             "revenue_cents"), strs=("customer_name",))
        fleet_vehicles = as_int(fleet_entry, "vehicles")
        fleet_entry["energy_per_vehicle_mwh"] = (
            round_ratio(as_int(fleet_entry, "energy_mwh"), fleet_vehicles)
            if fleet_vehicles else 0)
        fleet_entries.append(fleet_entry)
    return {
        "period": period_pair(fleet_start, fleet_end), "customers": fleet_entries,
        "customer_count": len(fleet_source),
        "customers_with_vehicles": sum(1 for r in fleet_source if int(r["vehicles"])),
        "truncated": len(fleet_source) > limit, "limit": limit,
    }


def utilisation(conn: sqlite3.Connection, use_start: date,
                use_end: date, *, limit: int = 20) -> Record:
    """Per-vehicle period charging, idle vehicles included.

    Milli-cycles put energy against battery size (20 kWh through a
    50 kWh pack is 400), so a small car worked hard is visible
    beside a large car barely used. Plates never render.
    """
    common.validate_limit(limit, 433)
    use_bounds = period_bounds(use_start, use_end)
    use_source = conn.execute(
        "SELECT uv.id AS vehicle_id, COALESCE(uv.make, '') AS make,"
        " COALESCE(uv.model, '') AS model,"
        " COALESCE(uv.connector_standard, 'unknown') AS standard,"
        " COALESCE(uv.battery_capacity_kwh, 0) AS battery_kwh,"
        " COALESCE(uv.max_charge_kw, 0) AS max_charge_kw,"
        " uv.customer_id AS customer_id, COUNT(usess.id) AS sessions,"
        " COALESCE(SUM(usess.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(usess.amount_cents), 0) AS revenue_cents,"
        " COALESCE(MAX(usess.ended_at), '') AS last_ended_at"
        " FROM vehicles uv LEFT JOIN sessions usess"
        " ON usess.vehicle_id = uv.id AND usess.status = 'completed'"
        " AND usess.ended_at >= ? AND usess.ended_at < ?"
        " GROUP BY uv.id ORDER BY energy_mwh DESC, uv.id", use_bounds).fetchall()
    use_entries: list[Record] = []
    for use_row in use_source[:limit]:
        use_entry = typed_row(
            use_row, ints=("vehicle_id", "battery_kwh", "max_charge_kw",
                           "customer_id", "sessions", "energy_mwh", "revenue_cents"),
            strs=("make", "model", "standard", "last_ended_at"))
        use_battery = as_int(use_entry, "battery_kwh")
        use_sessions = as_int(use_entry, "sessions")
        use_entry["milli_cycles"] = (
            round_ratio(as_int(use_entry, "energy_mwh"), use_battery * 1000)
            if use_battery else 0)
        use_entry["average_session_energy_mwh"] = (
            round_ratio(as_int(use_entry, "energy_mwh"), use_sessions)
            if use_sessions else 0)
        use_entries.append(use_entry)
    return {
        "period": period_pair(use_start, use_end), "vehicles": use_entries,
        "vehicle_count": len(use_source),
        "active_vehicles": sum(1 for r in use_source if int(r["sessions"])),
        "idle_vehicles": sum(1 for r in use_source if not int(r["sessions"])),
        "truncated": len(use_source) > limit, "limit": limit,
    }


def charge_capability(conn: sqlite3.Connection, capab_start: date,
                      capab_end: date) -> Record:
    """Vehicles by maximum charge rate against the plug estate.

    A fleet of 200 kW cars on 50 kW plugs is a planning mismatch
    this report names: capability bands beside how many installed
    connectors can actually serve the fastest band.
    """
    capab_bounds = period_bounds(capab_start, capab_end)
    capab_source = conn.execute(
        "SELECT CASE WHEN kv.max_charge_kw IS NULL THEN 'unknown'"
        " WHEN kv.max_charge_kw < 50 THEN 'under_50'"
        " WHEN kv.max_charge_kw < 100 THEN '50_to_99'"
        " WHEN kv.max_charge_kw < 150 THEN '100_to_149'"
        " ELSE '150_plus' END AS capability_band,"
        " COUNT(DISTINCT kv.id) AS vehicles, COUNT(ksess.id) AS sessions,"
        " COALESCE(SUM(ksess.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ksess.amount_cents), 0) AS revenue_cents"
        " FROM vehicles kv LEFT JOIN sessions ksess"
        " ON ksess.vehicle_id = kv.id AND ksess.status = 'completed'"
        " AND ksess.ended_at >= ? AND ksess.ended_at < ?"
        " GROUP BY capability_band", capab_bounds).fetchall()
    estate_row = conn.execute(
        "SELECT COUNT(*) AS connectors,"
        " COALESCE(MAX(kc.max_power_kw), 0) AS peak_connector_kw,"
        " COALESCE(SUM(kc.max_power_kw >= 150), 0) AS fast_connectors"
        " FROM connectors kc").fetchone()
    capab_found = {str(r["capability_band"]): r for r in capab_source}
    capab_total = sum(int(r["vehicles"]) for r in capab_source)
    capab_rows: list[Record] = []
    for capab_label in ("unknown", "under_50", "50_to_99", "100_to_149", "150_plus"):
        capab_row = capab_found.get(capab_label)
        if capab_row is None:
            capab_rows.append({
                "capability_band": capab_label, "vehicles": 0, "sessions": 0,
                "energy_mwh": 0, "revenue_cents": 0, "share_permille": 0,
                "average_session_energy_mwh": 0})
        else:
            capab_entry = typed_row(
                capab_row, ints=("vehicles", "sessions", "energy_mwh", "revenue_cents"),
                strs=("capability_band",))
            capab_sessions = as_int(capab_entry, "sessions")
            capab_entry["share_permille"] = permille_of(
                as_int(capab_entry, "vehicles"), capab_total)
            capab_entry["average_session_energy_mwh"] = (
                round_ratio(as_int(capab_entry, "energy_mwh"), capab_sessions)
                if capab_sessions else 0)
            capab_rows.append(capab_entry)
    return {
        "period": period_pair(capab_start, capab_end), "bands": capab_rows,
        "connectors": int(estate_row["connectors"]),
        "peak_connector_kw": int(estate_row["peak_connector_kw"]),
        "fast_connectors": int(estate_row["fast_connectors"]),
        **common.totals_of(capab_rows, ("vehicles", "sessions", "energy_mwh")),
    }
