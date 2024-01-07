"""Network analysis: site footprint, charge-point estate and cohorts.

Read models over sites and charge points. Joins are aggregated in
SQL with distinct counts where a site or point would otherwise be
counted once per connector; grid capacity is summed per site in a
first pass so connector rows cannot inflate it.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, totals_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record


def site_status_mix(conn: sqlite3.Connection) -> Record:
    """Sites by lifecycle status with estate and grid totals.

    Grid capacity is summed in a site-only pass, then charge-point
    and connector counts are merged by status, so a site with many
    plugs contributes its grid connection exactly once.
    """
    site_source = conn.execute(
        "SELECT status AS site_status, COUNT(*) AS sites,"
        " COALESCE(SUM(grid_capacity_kw), 0) AS grid_capacity_kw,"
        " COUNT(DISTINCT country_code) AS countries,"
        " COUNT(DISTINCT timezone) AS timezones"
        " FROM sites GROUP BY status").fetchall()
    estate_source = conn.execute(
        "SELECT es.status AS estate_status,"
        " COUNT(DISTINCT ep.id) AS charge_points,"
        " COUNT(DISTINCT CASE WHEN ep.status = 'online' THEN ep.id END) AS online_points,"
        " COUNT(DISTINCT CASE WHEN ep.status = 'faulted' THEN ep.id END) AS faulted_points,"
        " COUNT(ec.id) AS connectors,"
        " COALESCE(SUM(ec.status = 'available'), 0) AS available_connectors,"
        " COALESCE(SUM(ec.status = 'charging'), 0) AS charging_connectors,"
        " COALESCE(SUM(ec.max_power_kw), 0) AS connector_power_kw"
        " FROM sites es LEFT JOIN charge_points ep ON ep.site_id = es.id"
        " LEFT JOIN connectors ec ON ec.charge_point_id = ep.id"
        " GROUP BY es.status").fetchall()
    estate_by_status = {str(r["estate_status"]): r for r in estate_source}
    site_found = {str(r["site_status"]): r for r in site_source}
    site_status_rows: list[Record] = []
    for status_label in ("planned", "active", "maintenance", "decommissioned"):
        site_row = site_found.get(status_label)
        estate_row = estate_by_status.get(status_label)

        def site_value(field: str, source: sqlite3.Row | None = site_row) -> int:
            return int(source[field]) if source else 0

        def estate_value(field: str, estate: sqlite3.Row | None = estate_row) -> int:
            return int(estate[field]) if estate else 0

        status_entry: Record = {
            "site_status": status_label, "sites": site_value("sites"),
            "grid_capacity_kw": site_value("grid_capacity_kw"),
            "countries": site_value("countries"), "timezones": site_value("timezones"),
            "charge_points": estate_value("charge_points"),
            "online_points": estate_value("online_points"),
            "faulted_points": estate_value("faulted_points"),
            "connectors": estate_value("connectors"),
            "available_connectors": estate_value("available_connectors"),
            "charging_connectors": estate_value("charging_connectors"),
            "connector_power_kw": estate_value("connector_power_kw"),
        }
        status_points = as_int(status_entry, "charge_points")
        status_entry["connectors_per_point_milli"] = (
            average_milli(as_int(status_entry, "connectors"), status_points)
            if status_points else 0)
        status_entry["online_permille"] = permille_of(
            as_int(status_entry, "online_points"), status_points)
        status_entry["plug_power_vs_grid_permille"] = permille_of(
            as_int(status_entry, "connector_power_kw"),
            as_int(status_entry, "grid_capacity_kw"))
        site_status_rows.append(status_entry)
    return {
        "statuses": site_status_rows,
        **totals_of(site_status_rows, ("sites", "grid_capacity_kw", "charge_points", "connectors")),
        "active_sites": as_int(site_status_rows[1], "sites"),
    }


def country_footprint(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Estate footprint by country, unknown country named apart.

    A per-site first pass keeps grid capacity honest; the country
    rollup then sums sites, points, plugs and nameplate power.
    Timezone spread is counted because operating hours and tariffs
    follow local time even when reporting is in UTC.
    """
    validate_limit(limit, maximum=353)
    country_source = conn.execute(
        "WITH site_rollup AS ("
        " SELECT cs.id AS site_id, COALESCE(cs.country_code, 'unknown') AS country_code,"
        " cs.status AS site_status, cs.grid_capacity_kw AS grid_kw,"
        " cs.timezone AS timezone, COUNT(DISTINCT cp.id) AS charge_points,"
        " COUNT(DISTINCT CASE WHEN cp.status = 'online' THEN cp.id END) AS online_points,"
        " COUNT(cc.id) AS connectors,"
        " COALESCE(SUM(cc.max_power_kw), 0) AS connector_power_kw,"
        " COUNT(DISTINCT cc.standard) AS standards"
        " FROM sites cs LEFT JOIN charge_points cp ON cp.site_id = cs.id"
        " LEFT JOIN connectors cc ON cc.charge_point_id = cp.id"
        " GROUP BY cs.id, cs.country_code, cs.status, cs.grid_capacity_kw, cs.timezone)"
        " SELECT country_code, COUNT(*) AS sites,"
        " COALESCE(SUM(site_status = 'active'), 0) AS active_sites,"
        " COALESCE(SUM(grid_kw), 0) AS grid_capacity_kw,"
        " COALESCE(SUM(charge_points), 0) AS charge_points,"
        " COALESCE(SUM(online_points), 0) AS online_points,"
        " COALESCE(SUM(connectors), 0) AS connectors,"
        " COALESCE(SUM(connector_power_kw), 0) AS connector_power_kw,"
        " COUNT(DISTINCT timezone) AS timezones, MAX(standards) AS max_site_standards"
        " FROM site_rollup GROUP BY country_code"
        " ORDER BY sites DESC, connectors DESC, country_code").fetchall()
    country_rows: list[Record] = []
    for country_row in country_source[:limit]:
        country_entry = typed_row(
            country_row, ints=("sites", "active_sites", "grid_capacity_kw",
                               "charge_points", "online_points", "connectors",
                               "connector_power_kw", "timezones", "max_site_standards"),
            strs=("country_code",))
        country_entry["online_permille"] = permille_of(
            as_int(country_entry, "online_points"),
            as_int(country_entry, "charge_points"))
        country_entry["connectors_per_site_milli"] = average_milli(
            as_int(country_entry, "connectors"), as_int(country_entry, "sites"))
        country_entry["grid_per_site_milli_kw"] = average_milli(
            as_int(country_entry, "grid_capacity_kw"), as_int(country_entry, "sites"))
        country_rows.append(country_entry)
    return {
        "countries": country_rows, "country_total": len(country_source),
        "truncated": len(country_source) > limit, "limit": limit,
        **totals_of(country_rows, ("sites", "connectors")),
        "unknown_country_sites": sum(as_int(r, "sites") for r in country_rows
                                     if r["country_code"] == "unknown"),
    }


def charge_point_status_mix(conn: sqlite3.Connection) -> Record:
    """Charge points by operating status with connector estate.

    Heartbeat presence is counted separately from status: an online
    point that has never reported is a different problem from an
    offline point that reported yesterday. Firmware and vendor
    spread show how mixed each status slice is.
    """
    point_source = conn.execute(
        "SELECT pp.status AS point_status, COUNT(DISTINCT pp.id) AS charge_points,"
        " COUNT(DISTINCT pp.site_id) AS sites, COUNT(pc.id) AS connectors,"
        " COALESCE(SUM(pc.max_power_kw), 0) AS connector_power_kw,"
        " COALESCE(SUM(pc.status = 'available'), 0) AS available_connectors,"
        " COALESCE(SUM(pc.status = 'faulted'), 0) AS faulted_connectors,"
        " COUNT(DISTINCT pp.firmware_version) AS firmware_versions,"
        " COUNT(DISTINCT pp.vendor) AS vendors,"
        " COUNT(DISTINCT CASE WHEN pp.last_heartbeat_at IS NOT NULL"
        " THEN pp.id END) AS heartbeat_seen"
        " FROM charge_points pp"
        " LEFT JOIN connectors pc ON pc.charge_point_id = pp.id"
        " GROUP BY pp.status ORDER BY pp.status").fetchall()
    point_found = {str(r["point_status"]): r for r in point_source}
    point_status_rows: list[Record] = []
    for point_label in ("online", "offline", "faulted", "maintenance", "decommissioned"):
        point_row = point_found.get(point_label)
        if point_row is None:
            point_status_rows.append({
                "point_status": point_label, "charge_points": 0, "sites": 0,
                "connectors": 0, "connector_power_kw": 0, "available_connectors": 0,
                "faulted_connectors": 0, "firmware_versions": 0, "vendors": 0,
                "heartbeat_seen": 0,
                "heartbeat_permille": 0, "connectors_per_point_milli": 0})
        else:
            point_entry = typed_row(
                point_row, ints=("charge_points", "sites", "connectors",
                                 "connector_power_kw", "available_connectors",
                                 "faulted_connectors", "firmware_versions", "vendors",
                                 "heartbeat_seen"),
                strs=("point_status",))
            point_total = as_int(point_entry, "charge_points")
            point_entry["heartbeat_permille"] = permille_of(
                as_int(point_entry, "heartbeat_seen"), point_total)
            point_entry["connectors_per_point_milli"] = average_milli(
                as_int(point_entry, "connectors"), point_total)
            point_status_rows.append(point_entry)
    return {
        "statuses": point_status_rows,
        **totals_of(point_status_rows, ("charge_points", "connectors")),
        "online_points": as_int(point_status_rows[0], "charge_points"),
        "faulted_points": as_int(point_status_rows[2], "charge_points"),
        "heartbeat_seen": sum(as_int(r, "heartbeat_seen") for r in point_status_rows),
    }


def firmware_mix(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Charge-point estate by firmware version, health beside size.

    A version with every point faulted matters more than its fleet
    share; online and faulted counts ride along so a bad rollout
    is visible before it is large.
    """
    validate_limit(limit, maximum=457)
    firmware_source = conn.execute(
        "SELECT COALESCE(fcp.firmware_version, 'unknown') AS firmware_version,"
        " COUNT(DISTINCT fcp.id) AS charge_points,"
        " COUNT(DISTINCT fcp.site_id) AS sites,"
        " COALESCE(SUM(fcp.status = 'online'), 0) AS online,"
        " COALESCE(SUM(fcp.status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(fcp.status = 'offline'), 0) AS offline,"
        " COUNT(DISTINCT fcon.id) AS connectors,"
        " COALESCE(SUM(fcp.max_power_kw), 0) AS point_power_kw"
        " FROM charge_points fcp"
        " LEFT JOIN connectors fcon ON fcon.charge_point_id = fcp.id"
        " GROUP BY firmware_version"
        " ORDER BY charge_points DESC, firmware_version").fetchall()
    firmware_total = sum(int(r["charge_points"]) for r in firmware_source)
    firmware_rows: list[Record] = []
    for firmware_row in firmware_source[:limit]:
        firmware_entry = typed_row(
            firmware_row, ints=("charge_points", "sites", "online", "faulted",
                                "offline", "connectors", "point_power_kw"),
            strs=("firmware_version",))
        firmware_points = as_int(firmware_entry, "charge_points")
        firmware_entry["share_permille"] = permille_of(firmware_points, firmware_total)
        firmware_entry["online_permille"] = permille_of(
            as_int(firmware_entry, "online"), firmware_points)
        firmware_entry["average_point_milli_kw"] = average_milli(
            as_int(firmware_entry, "point_power_kw"), firmware_points)
        firmware_rows.append(firmware_entry)
    return {
        "versions": firmware_rows, "charge_points": firmware_total,
        "version_count": len(firmware_source),
        "truncated": len(firmware_source) > limit, "limit": limit,
        **totals_of(firmware_rows, ("online", "faulted", "connectors")),
    }
