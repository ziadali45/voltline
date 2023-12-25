"""Connector analysis: status, power, cable and outcome shape.

Read models over installed plugs. Nameplate power is summed from
connector rows; session energy and revenue join only completed
sessions where a report says so, and idle plugs remain listed with
zero use rather than disappearing from the estate.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def status_mix(conn: sqlite3.Connection) -> Record:
    """Connectors by operating status, empty statuses included.

    Cable length is averaged only over plugs whose length is known;
    missing lengths are counted beside the average so a precise
    looking mean over two plugs cannot hide fifty unknowns.
    """
    plug_source = conn.execute(
        "SELECT kp.status AS plug_status, COUNT(*) AS connectors,"
        " COUNT(DISTINCT kp.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT kcp.site_id) AS sites,"
        " COUNT(DISTINCT kp.standard) AS standards,"
        " COALESCE(SUM(kp.max_power_kw), 0) AS connector_power_kw,"
        " COALESCE(SUM(kp.cable_length_m IS NOT NULL), 0) AS cable_known,"
        " COALESCE(SUM(kp.cable_length_m), 0) AS cable_total_m,"
        " COALESCE(MAX(kp.max_power_kw), 0) AS fastest_kw"
        " FROM connectors kp"
        " JOIN charge_points kcp ON kcp.id = kp.charge_point_id"
        " GROUP BY kp.status ORDER BY kp.status").fetchall()
    plug_found = {str(r["plug_status"]): r for r in plug_source}
    plug_status_rows: list[Record] = []
    for plug_label in ("available", "charging", "reserved", "faulted", "offline"):
        plug_row = plug_found.get(plug_label)
        if plug_row is None:
            plug_status_rows.append({
                "plug_status": plug_label, "connectors": 0, "charge_points": 0,
                "sites": 0, "standards": 0, "connector_power_kw": 0,
                "cable_known": 0, "cable_total_m": 0, "fastest_kw": 0,
                "average_power_milli_kw": 0, "average_cable_milli_m": 0,
                "cable_known_permille": 0})
        else:
            plug_entry = typed_row(
                plug_row, ints=("connectors", "charge_points", "sites", "standards",
                                "connector_power_kw", "cable_known", "cable_total_m",
                                "fastest_kw"),
                strs=("plug_status",))
            plug_connectors = as_int(plug_entry, "connectors")
            plug_entry["average_power_milli_kw"] = average_milli(
                as_int(plug_entry, "connector_power_kw"), plug_connectors)
            plug_entry["average_cable_milli_m"] = (
                average_milli(as_int(plug_entry, "cable_total_m"),
                              as_int(plug_entry, "cable_known"))
                if as_int(plug_entry, "cable_known") else 0)
            plug_entry["cable_known_permille"] = permille_of(
                as_int(plug_entry, "cable_known"), plug_connectors)
            plug_status_rows.append(plug_entry)
    return {
        "statuses": plug_status_rows,
        "connectors": sum(as_int(r, "connectors") for r in plug_status_rows),
        "available_connectors": as_int(plug_status_rows[0], "connectors"),
        "faulted_connectors": as_int(plug_status_rows[3], "connectors"),
        "connector_power_kw": sum(as_int(r, "connector_power_kw")
                                  for r in plug_status_rows),
        "cable_known": sum(as_int(r, "cable_known") for r in plug_status_rows),
    }


def power_bands(conn: sqlite3.Connection, nameplate_start: date,
                nameplate_end: date) -> Record:
    """Connector nameplate bands against completed use in a period.

    Bands are under 22 kW, 22-49, 50-149 and 150-plus: the AC,
    fast-AC, DC and high-power DC splits operators plan around.
    Energy per installed kW exposes oversized plugs earning little.
    """
    band_window = period_bounds(nameplate_start, nameplate_end)
    band_source = conn.execute(
        "SELECT CASE WHEN bp.max_power_kw < 22 THEN 'under_22kw'"
        " WHEN bp.max_power_kw < 50 THEN '22_to_49kw'"
        " WHEN bp.max_power_kw < 150 THEN '50_to_149kw'"
        " ELSE '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT bp.id) AS connectors,"
        " COUNT(DISTINCT bcp.site_id) AS sites,"
        " COALESCE(SUM(bp.max_power_kw), 0) AS connector_power_kw,"
        " COUNT(bs.id) AS completed_sessions,"
        " COALESCE(SUM(bs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(bs.amount_cents), 0) AS revenue_cents,"
        " COUNT(DISTINCT bs.customer_id) AS customers"
        " FROM connectors bp"
        " JOIN charge_points bcp ON bcp.id = bp.charge_point_id"
        " LEFT JOIN sessions bs ON bs.connector_id = bp.id"
        " AND bs.status = 'completed' AND bs.ended_at >= ? AND bs.ended_at < ?"
        " GROUP BY power_band", band_window).fetchall()
    band_found = {str(r["power_band"]): r for r in band_source}
    power_band_rows: list[Record] = []
    for band_label in ("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw"):
        band_row = band_found.get(band_label)
        if band_row is None:
            power_band_rows.append({
                "power_band": band_label, "connectors": 0, "sites": 0,
                "connector_power_kw": 0, "completed_sessions": 0, "energy_mwh": 0,
                "revenue_cents": 0, "customers": 0, "energy_per_kw_milli_mwh": 0,
                "revenue_per_connector_milli_cents": 0, "session_share_permille": 0})
        else:
            band_entry = typed_row(
                band_row, ints=("connectors", "sites", "connector_power_kw",
                                "completed_sessions", "energy_mwh", "revenue_cents",
                                "customers"),
                strs=("power_band",))
            band_entry["energy_per_kw_milli_mwh"] = (
                average_milli(as_int(band_entry, "energy_mwh"),
                              as_int(band_entry, "connector_power_kw"))
                if as_int(band_entry, "connector_power_kw") else 0)
            band_entry["revenue_per_connector_milli_cents"] = average_milli(
                as_int(band_entry, "revenue_cents"), as_int(band_entry, "connectors"))
            power_band_rows.append(band_entry)
    total_band_sessions = sum(as_int(r, "completed_sessions") for r in power_band_rows)
    for band_entry in power_band_rows:
        band_entry["session_share_permille"] = permille_of(
            as_int(band_entry, "completed_sessions"), total_band_sessions)
    return {
        "period": period_pair(nameplate_start, nameplate_end), "bands": power_band_rows,
        "connectors": sum(as_int(r, "connectors") for r in power_band_rows),
        "completed_sessions": total_band_sessions,
        **common.totals_of(power_band_rows, ("energy_mwh", "revenue_cents")),
    }


def cable_profile(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Cable length coverage and reach by connector standard.

    Reach matters for bay layout: a standard whose cables average
    three metres cannot serve the same bays as one averaging seven.
    Missing lengths are counted, never treated as zero reach.
    """
    common.validate_limit(limit, maximum=373)
    cable_source = conn.execute(
        "SELECT lp.standard AS standard, COUNT(*) AS connectors,"
        " COUNT(DISTINCT lp.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT lcp.site_id) AS sites,"
        " COALESCE(SUM(lp.cable_length_m IS NOT NULL), 0) AS cable_known,"
        " COALESCE(SUM(lp.cable_length_m IS NULL), 0) AS cable_missing,"
        " COALESCE(SUM(lp.cable_length_m), 0) AS cable_total_m,"
        " MIN(lp.cable_length_m) AS shortest_cable_m,"
        " MAX(lp.cable_length_m) AS longest_cable_m,"
        " COALESCE(SUM(lp.status = 'available'), 0) AS available_connectors,"
        " COALESCE(SUM(lp.status = 'faulted'), 0) AS faulted_connectors,"
        " COALESCE(SUM(lp.max_power_kw), 0) AS connector_power_kw"
        " FROM connectors lp"
        " JOIN charge_points lcp ON lcp.id = lp.charge_point_id"
        " GROUP BY lp.standard"
        " ORDER BY cable_missing DESC, connectors DESC, lp.standard").fetchall()
    cable_rows: list[Record] = []
    for cable_row in cable_source[:limit]:
        cable_entry = typed_row(
            cable_row, ints=("connectors", "charge_points", "sites", "cable_known",
                             "cable_missing", "cable_total_m", "available_connectors",
                             "faulted_connectors", "connector_power_kw"), strs=("standard",))
        cable_entry["shortest_cable_m"] = cable_row["shortest_cable_m"]
        cable_entry["longest_cable_m"] = cable_row["longest_cable_m"]
        cable_entry["average_cable_milli_m"] = (
            average_milli(as_int(cable_entry, "cable_total_m"),
                          as_int(cable_entry, "cable_known"))
            if as_int(cable_entry, "cable_known") else 0)
        cable_connectors = as_int(cable_entry, "connectors")
        cable_entry["cable_known_permille"] = permille_of(
            as_int(cable_entry, "cable_known"), cable_connectors)
        cable_entry["available_permille"] = permille_of(
            as_int(cable_entry, "available_connectors"), cable_connectors)
        cable_rows.append(cable_entry)
    return {
        "standards": cable_rows, "standard_total": len(cable_source),
        "truncated": len(cable_source) > limit, "limit": limit,
        **common.totals_of(cable_rows, ("connectors", "cable_missing", "cable_known")),
    }


def site_balance(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Connector standard balance per site against grid capacity.

    Dominant-standard share shows single-standard dependence: a site
    that is all CCS serves no CHAdeMO driver however many plugs it
    has. Plug power against grid capacity is nameplate exposure,
    not a load forecast.
    """
    common.validate_limit(limit, maximum=379)
    balance_source = conn.execute(
        "SELECT sb.id AS site_id, sb.code AS site_code, sb.status AS site_status,"
        " sb.grid_capacity_kw AS grid_capacity_kw, COUNT(sp.id) AS connectors,"
        " COALESCE(SUM(sp.standard = 'ccs'), 0) AS ccs_connectors,"
        " COALESCE(SUM(sp.standard = 'chademo'), 0) AS chademo_connectors,"
        " COALESCE(SUM(sp.standard = 'type2'), 0) AS type2_connectors,"
        " COALESCE(SUM(sp.standard NOT IN ('ccs', 'chademo', 'type2')), 0)"
        " AS other_connectors,"
        " COUNT(DISTINCT sp.standard) AS standards,"
        " COALESCE(SUM(sp.status = 'available'), 0) AS available_connectors,"
        " COALESCE(SUM(sp.status = 'faulted'), 0) AS faulted_connectors,"
        " COALESCE(SUM(sp.max_power_kw), 0) AS connector_power_kw"
        " FROM sites sb"
        " LEFT JOIN charge_points scp ON scp.site_id = sb.id"
        " LEFT JOIN connectors sp ON sp.charge_point_id = scp.id"
        " GROUP BY sb.id, sb.code, sb.status, sb.grid_capacity_kw"
        " ORDER BY connectors DESC, sb.id").fetchall()
    balance_rows: list[Record] = []
    for balance_row in balance_source[:limit]:
        balance_entry = typed_row(
            balance_row, ints=("site_id", "grid_capacity_kw", "connectors",
                               "ccs_connectors", "chademo_connectors", "type2_connectors",
                               "other_connectors", "standards", "available_connectors",
                               "faulted_connectors", "connector_power_kw"),
            strs=("site_status", "site_code"))
        dominant = max(as_int(balance_entry, "ccs_connectors"),
                       as_int(balance_entry, "chademo_connectors"),
                       as_int(balance_entry, "type2_connectors"),
                       as_int(balance_entry, "other_connectors"))
        balance_entry["dominant_standard_connectors"] = dominant
        balance_connectors = as_int(balance_entry, "connectors")
        balance_entry["dominant_share_permille"] = permille_of(dominant, balance_connectors)
        balance_entry["plug_power_vs_grid_permille"] = permille_of(
            as_int(balance_entry, "connector_power_kw"),
            as_int(balance_entry, "grid_capacity_kw"))
        balance_entry["available_permille"] = permille_of(
            as_int(balance_entry, "available_connectors"), balance_connectors)
        balance_rows.append(balance_entry)
    return {
        "sites": balance_rows, "site_total": len(balance_source),
        "truncated": len(balance_source) > limit, "limit": limit,
        "connectors": sum(as_int(r, "connectors") for r in balance_rows),
        "single_standard_sites": sum(1 for r in balance_rows
                                     if as_int(r, "standards") == 1),
        "empty_sites": sum(1 for r in balance_rows if as_int(r, "connectors") == 0),
    }


def standard_power_matrix(conn: sqlite3.Connection) -> Record:
    """Installed plugs by connector standard and nameplate power band.

    A standard present only at slow power is a different estate
    promise from the same standard at rapid power; the matrix keeps
    standard coverage and charging speed in one view.
    """
    matrix_source = conn.execute(
        "SELECT cm.standard AS standard, COUNT(*) AS connectors,"
        " COALESCE(SUM(cm.max_power_kw <= 22), 0) AS slow,"
        " COALESCE(SUM(cm.max_power_kw BETWEEN 23 AND 100), 0) AS fast,"
        " COALESCE(SUM(cm.max_power_kw BETWEEN 101 AND 200), 0) AS rapid,"
        " COALESCE(SUM(cm.max_power_kw > 200), 0) AS ultra,"
        " COALESCE(SUM(cm.max_power_kw), 0) AS capacity_kw,"
        " COALESCE(SUM(cm.status = 'available'), 0) AS available,"
        " COUNT(DISTINCT cm.charge_point_id) AS charge_points"
        " FROM connectors cm GROUP BY cm.standard").fetchall()
    matrix_found = {str(r["standard"]): r for r in matrix_source}
    matrix_total = sum(int(r["connectors"]) for r in matrix_source)
    matrix_rows: list[Record] = []
    for matrix_label in ("ccs", "chademo", "type2", "type1", "nacs", "gbt"):
        matrix_row = matrix_found.get(matrix_label)
        if matrix_row is None:
            matrix_rows.append({
                "standard": matrix_label, "connectors": 0, "slow": 0,
                "fast": 0, "rapid": 0, "ultra": 0, "capacity_kw": 0,
                "available": 0, "charge_points": 0, "share_permille": 0,
                "average_power_milli_kw": 0})
        else:
            matrix_entry = typed_row(
                matrix_row, ints=("connectors", "slow", "fast", "rapid",
                                  "ultra", "capacity_kw", "available",
                                  "charge_points"), strs=("standard",))
            matrix_count = as_int(matrix_entry, "connectors")
            matrix_entry["share_permille"] = permille_of(matrix_count, matrix_total)
            matrix_entry["average_power_milli_kw"] = average_milli(
                as_int(matrix_entry, "capacity_kw"), matrix_count)
            matrix_rows.append(matrix_entry)
    matrix_largest = max(matrix_rows, key=lambda r: as_int(r, "connectors"))
    return {
        "standards": matrix_rows, "connectors": matrix_total,
        "largest_standard": matrix_largest["standard"],
        **common.totals_of(matrix_rows, ("slow", "fast", "rapid", "ultra",
                                         "capacity_kw", "available")),
    }
