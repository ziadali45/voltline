"""Connector analysis: status, power, cable and outcome shape.

Read models over installed plugs. Nameplate power is summed from
connector rows; session energy and revenue join only completed
sessions where a report says so, and idle plugs remain listed with
zero use rather than disappearing from the estate.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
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
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in power_band_rows),
        "revenue_cents": sum(as_int(r, "revenue_cents") for r in power_band_rows),
    }


def cable_profile(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Cable length coverage and reach by connector standard.

    Reach matters for bay layout: a standard whose cables average
    three metres cannot serve the same bays as one averaging seven.
    Missing lengths are counted, never treated as zero reach.
    """
    validate_limit(limit, maximum=373)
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
        "connectors": sum(as_int(r, "connectors") for r in cable_rows),
        "cable_missing": sum(as_int(r, "cable_missing") for r in cable_rows),
        "cable_known": sum(as_int(r, "cable_known") for r in cable_rows),
    }


def site_balance(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Connector standard balance per site against grid capacity.

    Dominant-standard share shows single-standard dependence: a site
    that is all CCS serves no CHAdeMO driver however many plugs it
    has. Plug power against grid capacity is nameplate exposure,
    not a load forecast.
    """
    validate_limit(limit, maximum=379)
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


def outcome_mix(conn: sqlite3.Connection, outcome_start: date,
                outcome_end: date, *, limit: int = 20) -> Record:
    """Session outcomes per connector in a period.

    Completion share divides completed by decided sessions
    (completed, cancelled and faulted); active sessions are named
    beside the rate. Idle plugs with no sessions still appear, so
    a connector nobody can use is not hidden by its own silence.
    """
    validate_limit(limit, maximum=383)
    outcome_window = period_bounds(outcome_start, outcome_end)
    outcome_source = conn.execute(
        "SELECT op.id AS connector_id, op.label AS label, op.standard AS standard,"
        " op.status AS plug_status, ocp.serial AS charge_point_serial,"
        " os.code AS site_code, COUNT(ose.id) AS sessions,"
        " COALESCE(SUM(ose.status = 'completed'), 0) AS completed_sessions,"
        " COALESCE(SUM(ose.status = 'cancelled'), 0) AS cancelled_sessions,"
        " COALESCE(SUM(ose.status = 'faulted'), 0) AS faulted_sessions,"
        " COALESCE(SUM(ose.status = 'active'), 0) AS active_sessions,"
        " COALESCE(SUM(CASE WHEN ose.status = 'completed' THEN ose.energy_mwh"
        " ELSE 0 END), 0) AS energy_mwh,"
        " COALESCE(SUM(CASE WHEN ose.status = 'completed' THEN ose.amount_cents"
        " ELSE 0 END), 0) AS revenue_cents,"
        " COALESCE(SUM(ose.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT ose.customer_id) AS customers"
        " FROM connectors op"
        " JOIN charge_points ocp ON ocp.id = op.charge_point_id"
        " JOIN sites os ON os.id = ocp.site_id"
        " LEFT JOIN sessions ose ON ose.connector_id = op.id"
        " AND ose.started_at >= ? AND ose.started_at < ?"
        " GROUP BY op.id, op.label, op.standard, op.status, ocp.serial, os.code"
        " ORDER BY faulted_sessions DESC, sessions DESC, op.id",
        outcome_window).fetchall()
    outcome_rows: list[Record] = []
    for outcome_row in outcome_source[:limit]:
        outcome_entry = typed_row(
            outcome_row, ints=("connector_id", "sessions", "completed_sessions",
                               "cancelled_sessions", "faulted_sessions",
                               "active_sessions", "energy_mwh", "revenue_cents",
                               "idle_minutes", "customers"),
            strs=("label", "standard", "plug_status", "charge_point_serial", "site_code"))
        decided_outcome = (as_int(outcome_entry, "completed_sessions")
                           + as_int(outcome_entry, "cancelled_sessions")
                           + as_int(outcome_entry, "faulted_sessions"))
        outcome_entry["decided_sessions"] = decided_outcome
        outcome_entry["completion_permille"] = permille_of(
            as_int(outcome_entry, "completed_sessions"), decided_outcome)
        outcome_entry["average_energy_milli_mwh"] = (
            average_milli(as_int(outcome_entry, "energy_mwh"),
                          as_int(outcome_entry, "completed_sessions"))
            if as_int(outcome_entry, "completed_sessions") else 0)
        outcome_rows.append(outcome_entry)
    return {
        "period": period_pair(outcome_start, outcome_end),
        "connectors": outcome_rows, "connector_total": len(outcome_source),
        "truncated": len(outcome_source) > limit, "limit": limit,
        "sessions": sum(as_int(r, "sessions") for r in outcome_rows),
        "completed_sessions": sum(as_int(r, "completed_sessions") for r in outcome_rows),
        "idle_connectors": sum(1 for r in outcome_rows if as_int(r, "sessions") == 0),
    }
