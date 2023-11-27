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
