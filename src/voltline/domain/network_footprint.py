"""Network footprint: vendor estate and installation cohorts."""

from __future__ import annotations

import sqlite3

from voltline.domain.common import as_int, permille_of, totals_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record


def vendor_footprint(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Charge-point estate by vendor and model, unknown named apart.

    Online share and faulted count sit beside fleet size so a small
    vendor with every point down is not hidden by a large healthy
    fleet. Connector power is plug nameplate, not point rating.
    """
    validate_limit(limit, maximum=359)
    footprint_source = conn.execute(
        "SELECT COALESCE(vp.vendor, 'unknown') AS vendor,"
        " COALESCE(vp.model, 'unknown') AS model,"
        " COUNT(DISTINCT vp.id) AS charge_points,"
        " COUNT(DISTINCT vp.site_id) AS sites, COUNT(vc.id) AS connectors,"
        " COALESCE(SUM(vc.max_power_kw), 0) AS connector_power_kw,"
        " COUNT(DISTINCT CASE WHEN vp.status = 'online' THEN vp.id END) AS online_points,"
        " COUNT(DISTINCT CASE WHEN vp.status = 'faulted' THEN vp.id END) AS faulted_points,"
        " COUNT(DISTINCT vp.firmware_version) AS firmware_versions,"
        " COUNT(DISTINCT vc.standard) AS standards"
        " FROM charge_points vp"
        " LEFT JOIN connectors vc ON vc.charge_point_id = vp.id"
        " GROUP BY vp.vendor, vp.model"
        " ORDER BY charge_points DESC, connectors DESC, vendor, model").fetchall()
    footprint_rows: list[Record] = []
    for footprint_row in footprint_source[:limit]:
        footprint_entry = typed_row(
            footprint_row, ints=("charge_points", "sites", "connectors",
                              "connector_power_kw", "online_points", "faulted_points",
                              "firmware_versions", "standards"),
            strs=("model", "vendor"))
        footprint_points = as_int(footprint_entry, "charge_points")
        footprint_entry["online_permille"] = permille_of(
            as_int(footprint_entry, "online_points"), footprint_points)
        footprint_entry["faulted_permille"] = permille_of(
            as_int(footprint_entry, "faulted_points"), footprint_points)
        footprint_entry["connectors_per_point_milli"] = average_milli(
            as_int(footprint_entry, "connectors"), footprint_points)
        footprint_entry["power_per_connector_milli_kw"] = (
            average_milli(as_int(footprint_entry, "connector_power_kw"),
                          as_int(footprint_entry, "connectors"))
            if as_int(footprint_entry, "connectors") else 0)
        footprint_rows.append(footprint_entry)
    return {
        "vendor_models": footprint_rows, "group_total": len(footprint_source),
        "truncated": len(footprint_source) > limit, "limit": limit,
        **totals_of(footprint_rows, ("charge_points", "connectors")),
        "unknown_groups": sum(1 for r in footprint_rows
                              if r["vendor"] == "unknown"),
    }


def installed_cohorts(conn: sqlite3.Connection, *, limit: int = 20) -> Record:
    """Charge points by installation year cohort.

    Unknown installation dates form their own cohort rather than
    being dropped or guessed. Online and faulted shares per cohort
    show whether older hardware is actually less reliable in this
    fleet, instead of assuming age alone proves it.
    """
    validate_limit(limit, maximum=367)
    cohort_source = conn.execute(
        "SELECT COALESCE(substr(ip.installed_on, 1, 4), 'unknown') AS cohort_year,"
        " COUNT(DISTINCT ip.id) AS charge_points,"
        " COUNT(DISTINCT ip.site_id) AS sites, COUNT(ic.id) AS connectors,"
        " COALESCE(SUM(ic.max_power_kw), 0) AS connector_power_kw,"
        " COUNT(DISTINCT CASE WHEN ip.status = 'online' THEN ip.id END) AS online_points,"
        " COUNT(DISTINCT CASE WHEN ip.status = 'faulted' THEN ip.id END) AS faulted_points,"
        " COUNT(DISTINCT ip.vendor) AS vendors,"
        " COUNT(DISTINCT ip.firmware_version) AS firmware_versions,"
        " MIN(ip.installed_on) AS earliest_installed_on,"
        " MAX(ip.installed_on) AS latest_installed_on"
        " FROM charge_points ip"
        " LEFT JOIN connectors ic ON ic.charge_point_id = ip.id"
        " GROUP BY cohort_year"
        " ORDER BY cohort_year = 'unknown', cohort_year").fetchall()
    cohort_rows: list[Record] = []
    for cohort_row in cohort_source[:limit]:
        cohort_entry = typed_row(
            cohort_row, ints=("charge_points", "sites", "connectors", "vendors",
                              "online_points", "faulted_points", "connector_power_kw",
                              "firmware_versions"),
            strs=("cohort_year",))
        cohort_entry["earliest_installed_on"] = cohort_row["earliest_installed_on"]
        cohort_entry["latest_installed_on"] = cohort_row["latest_installed_on"]
        cohort_points = as_int(cohort_entry, "charge_points")
        cohort_entry["online_permille"] = permille_of(
            as_int(cohort_entry, "online_points"), cohort_points)
        cohort_entry["faulted_permille"] = permille_of(
            as_int(cohort_entry, "faulted_points"), cohort_points)
        cohort_entry["connectors_per_point_milli"] = average_milli(
            as_int(cohort_entry, "connectors"), cohort_points)
        cohort_rows.append(cohort_entry)
    return {
        "cohorts": cohort_rows, "cohort_total": len(cohort_source),
        "truncated": len(cohort_source) > limit, "limit": limit,
        "charge_points": sum(as_int(r, "charge_points") for r in cohort_rows),
        "unknown_cohort_points": sum(as_int(r, "charge_points") for r in cohort_rows
                                     if r["cohort_year"] == "unknown"),
        "oldest_cohort": cohort_rows[0]["cohort_year"] if cohort_rows else None,
    }


def grid_bands(conn: sqlite3.Connection) -> Record:
    """Sites by grid-capacity band with the estate each band carries.

    Grid capacity is summed per site once; points and connectors
    are distinct counts, so a large site cannot inflate its band
    by having many plugs on few points.
    """
    grid_source = conn.execute(
        "SELECT CASE WHEN gs.grid_capacity_kw < 100 THEN 'under_100'"
        " WHEN gs.grid_capacity_kw < 250 THEN '100_to_249'"
        " WHEN gs.grid_capacity_kw < 500 THEN '250_to_499'"
        " WHEN gs.grid_capacity_kw < 1000 THEN '500_to_999'"
        " ELSE '1000_plus' END AS grid_band, COUNT(DISTINCT gs.id) AS sites,"
        " COALESCE(SUM(gs.grid_capacity_kw), 0) AS grid_capacity_kw,"
        " COUNT(DISTINCT gcp.id) AS charge_points,"
        " COUNT(DISTINCT gcon.id) AS connectors,"
        " COALESCE(SUM(gs.status = 'active'), 0) AS active_sites"
        " FROM sites gs LEFT JOIN charge_points gcp ON gcp.site_id = gs.id"
        " LEFT JOIN connectors gcon ON gcon.charge_point_id = gcp.id"
        " GROUP BY grid_band").fetchall()
    grid_found = {str(r["grid_band"]): r for r in grid_source}
    grid_site_total = sum(int(r["sites"]) for r in grid_source)
    grid_rows: list[Record] = []
    for grid_label in ("under_100", "100_to_249", "250_to_499", "500_to_999",
                       "1000_plus"):
        grid_row = grid_found.get(grid_label)
        if grid_row is None:
            grid_rows.append({
                "grid_band": grid_label, "sites": 0, "grid_capacity_kw": 0,
                "charge_points": 0, "connectors": 0, "active_sites": 0,
                "share_permille": 0, "average_grid_milli_kw": 0})
        else:
            grid_entry = typed_row(
                grid_row, ints=("sites", "grid_capacity_kw", "charge_points",
                                "connectors", "active_sites"), strs=("grid_band",))
            grid_sites = as_int(grid_entry, "sites")
            grid_entry["share_permille"] = permille_of(grid_sites, grid_site_total)
            grid_entry["average_grid_milli_kw"] = average_milli(
                as_int(grid_entry, "grid_capacity_kw"), grid_sites)
            grid_rows.append(grid_entry)
    return {
        "bands": grid_rows, "sites": grid_site_total,
        **totals_of(grid_rows, ("grid_capacity_kw", "charge_points", "connectors")),
    }
