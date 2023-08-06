"""Customer read models: vehicle compatibility and message backlog."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, load, validate_limit
from voltline.money import round_ratio
from voltline.store import Record


def vehicle_compatibility(conn: sqlite3.Connection, vehicle_id: int) -> Record:
    """Whether a vehicle can charge here, and how fast at best.

    The estimate is 10-to-80 percent of battery capacity at the lower
    of vehicle acceptance and the fastest matching connector, rounded
    up to whole minutes. A vehicle with no recorded standard gets an
    explicit unknown verdict, not a guessed match.
    """
    vehicle_record = load(conn, "vehicle", vehicle_id)
    owner = load(conn, "customer", as_int(vehicle_record, "customer_id"))
    standard = vehicle_record.get("connector_standard")
    standards = [dict(row) for row in conn.execute(
        "SELECT installed_plug.standard AS standard, COUNT(*) AS connectors,"
        " COALESCE(SUM(installed_plug.status = 'available'), 0) AS available,"
        " COALESCE(SUM(installed_plug.max_power_kw), 0) AS installed_kw,"
        " MAX(installed_plug.max_power_kw) AS fastest_kw FROM connectors installed_plug"
        " GROUP BY installed_plug.standard ORDER BY installed_plug.standard").fetchall()]
    matching = next((row for row in standards if row["standard"] == standard),
                    None)
    matching_site_rows: list[Record] = []
    fastest = None
    if standard:
        matching_site_rows = [dict(row) for row in conn.execute(
            "SELECT location.id AS site_id, location.code AS site_code,"
            " COUNT(*) AS connectors,"
            " COALESCE(SUM(plug.status = 'available'), 0) AS available,"
            " MAX(plug.max_power_kw) AS fastest_kw FROM connectors plug"
            " JOIN charge_points unit ON unit.id = plug.charge_point_id"
            " JOIN sites location ON location.id = unit.site_id"
            " WHERE plug.standard = ?"
            " GROUP BY location.id, location.code"
            " ORDER BY available DESC, location.id",
            (standard,)).fetchall()]
        fastest_row = conn.execute(
            "SELECT candidate.id AS connector_id, candidate.label AS label,"
            " candidate.status AS status,"
            " candidate.max_power_kw AS max_power_kw, station.serial AS serial,"
            " place.code AS site_code FROM connectors candidate"
            " JOIN charge_points station"
            " ON station.id = candidate.charge_point_id"
            " JOIN sites place ON place.id = station.site_id"
            " WHERE candidate.standard = ?"
            " ORDER BY candidate.max_power_kw DESC, candidate.id LIMIT 1",
            (standard,)).fetchone()
        fastest = dict(fastest_row) if fastest_row else None
    raw_vehicle_kw = vehicle_record.get("max_charge_kw")
    vehicle_kw = raw_vehicle_kw if isinstance(raw_vehicle_kw, int) else None
    raw_battery = vehicle_record.get("battery_capacity_kwh")
    battery = raw_battery if isinstance(raw_battery, int) else None
    effective_kw = None
    minutes = None
    if fastest is not None:
        connector_kw = int(fastest["max_power_kw"])
        effective_kw = min(int(vehicle_kw), connector_kw) if vehicle_kw else connector_kw
        if battery and effective_kw:
            numerator = int(battery) * 70 * 60
            denominator = 100 * effective_kw
            minutes = (numerator + denominator - 1) // denominator
    if not standard:
        verdict = "unknown_standard"
    elif matching is None:
        verdict = "incompatible"
    elif int(matching["available"]) > 0:
        verdict = "compatible"
    else:
        verdict = "matching_but_unavailable"
    return {
        "vehicle_id": vehicle_id, "plate": vehicle_record["plate"],
        "customer_id": as_int(vehicle_record, "customer_id"),
        "customer_name": owner["name"], "connector_standard": standard,
        "max_charge_kw": vehicle_kw, "battery_capacity_kwh": battery,
        "verdict": verdict,
        "matching_connectors": int(matching["connectors"]) if matching else 0,
        "available_connectors": int(matching["available"]) if matching else 0,
        "fastest_connector": fastest, "effective_power_kw": effective_kw,
        "estimated_10_to_80_minutes": minutes,
        "matching_sites": matching_site_rows, "installed_standards": standards,
    }
