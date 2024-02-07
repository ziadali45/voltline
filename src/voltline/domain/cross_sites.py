"""Cross-site reports: estate attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_timezone_sessions(conn: sqlite3.Connection,
                           sitzone_start: date, sitzone_end: date) -> Record:
    """Completed sessions by site timezone in a period.

    Tariff bands and idle rules run on local time, so a site with no
    timezone set prices against an assumption. Counting sessions by
    timezone, unset apart, shows how much charging depends on that
    assumption.
    """
    sitzone_bounds = period_bounds(sitzone_start, sitzone_end)
    sitzone_source = conn.execute(
        "SELECT COALESCE(sz.timezone, 'unset') AS timezone,"
        " COUNT(DISTINCT sz.id) AS sites,"
        " COUNT(DISTINCT szp.id) AS charge_points,"
        " COUNT(DISTINCT szc.id) AS connectors,"
        " COUNT(szs.id) AS sessions,"
        " COALESCE(SUM(szs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(szs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(szs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT szs.customer_id) AS customers"
        " FROM sites sz JOIN charge_points szp ON szp.site_id = sz.id JOIN connectors szc ON"
        " szc.charge_point_id = szp.id LEFT JOIN sessions szs ON szs.connector_id = szc.id"
        " AND szs.status = 'completed' AND szs.ended_at >= ? AND szs.ended_at < ?"
        " GROUP BY timezone ORDER BY sites DESC, timezone", sitzone_bounds).fetchall()
    sitzone_total = sum(int(r["sessions"]) for r in sitzone_source)
    sitzone_rows = label_rows(sitzone_source,
                              ints=("sites", "charge_points", "connectors", "sessions",
                                  "energy_mwh", "amount_cents", "idle_minutes", "customers"),
                              strs=("timezone",))
    for sitzone_entry in sitzone_rows:
        sitzone_entry["session_share_permille"] = permille_of(
            as_int(sitzone_entry, "sessions"), sitzone_total)
        sitzone_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(sitzone_entry, "amount_cents"), as_int(sitzone_entry, "sessions"))
        sitzone_entry["sessions_per_site_milli"] = average_milli_or_zero(
            as_int(sitzone_entry, "sessions"), as_int(sitzone_entry, "sites"))
    return {
        "period": period_pair(sitzone_start, sitzone_end), "timezones": sitzone_rows,
        "sites": sum(as_int(r, "sites") for r in sitzone_rows),
        "sessions": sum(as_int(r, "sessions") for r in sitzone_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in sitzone_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in sitzone_rows),
    }


def charge_point_vendor_sessions(conn: sqlite3.Connection,
                                 vendss_start: date, vendss_end: date) -> Record:
    """Completed sessions by charger vendor in a period.

    Fault counts by vendor say who breaks; sessions by vendor say who
    carries the load, and the two together give a failure rate per
    unit of use instead of a raw league table that punishes the
    biggest fleet.
    """
    vendss_bounds = period_bounds(vendss_start, vendss_end)
    vendss_source = conn.execute(
        "SELECT COALESCE(vcp.vendor, 'unknown_vendor') AS vendor,"
        " COUNT(DISTINCT vcp.id) AS charge_points,"
        " COUNT(DISTINCT vcn.id) AS connectors,"
        " COUNT(DISTINCT vcp.site_id) AS sites,"
        " COUNT(vss.id) AS sessions,"
        " COALESCE(SUM(vss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vss.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vss.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vss.customer_id) AS customers"
        " FROM charge_points vcp JOIN connectors vcn ON vcn.charge_point_id = vcp.id LEFT"
        " JOIN sessions vss ON vss.connector_id = vcn.id AND vss.status = 'completed' AND"
        " vss.ended_at >= ? AND vss.ended_at < ?"
        " GROUP BY vendor ORDER BY charge_points DESC, vendor", vendss_bounds).fetchall()
    vendss_total = sum(int(r["sessions"]) for r in vendss_source)
    vendss_rows = label_rows(vendss_source,
                             ints=("charge_points", "connectors", "sites", "sessions",
                                 "energy_mwh", "amount_cents", "idle_minutes", "customers"),
                             strs=("vendor",))
    for vendss_entry in vendss_rows:
        vendss_entry["session_share_permille"] = permille_of(
            as_int(vendss_entry, "sessions"), vendss_total)
        vendss_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(vendss_entry, "energy_mwh"), as_int(vendss_entry, "sessions"))
        vendss_entry["sessions_per_point_milli"] = average_milli_or_zero(
            as_int(vendss_entry, "sessions"), as_int(vendss_entry, "charge_points"))
    return {
        "period": period_pair(vendss_start, vendss_end), "vendors": vendss_rows,
        "charge_points": sum(as_int(r, "charge_points") for r in vendss_rows),
        "sessions": sum(as_int(r, "sessions") for r in vendss_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in vendss_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in vendss_rows),
    }


def connector_cable_band_sessions(conn: sqlite3.Connection,
                                  cabss_start: date, cabss_end: date) -> Record:
    """Completed sessions by connector cable length band in a period.

    Short cables force awkward parking and failed plugs, but only
    usage shows whether drivers avoid them or suffer them. Sessions by
    cable band, unknown length apart, separates a hardware problem
    from a data problem.
    """
    cabss_bounds = period_bounds(cabss_start, cabss_end)
    cabss_source = conn.execute(
        "SELECT CASE WHEN cbc.cable_length_m IS NULL THEN 'unknown' WHEN cbc.cable_length_m"
        " < 5 THEN 'under_5m' WHEN cbc.cable_length_m < 10 THEN '5_to_9m' ELSE '10_plus_m'"
        " END AS cable_band,"
        " COUNT(DISTINCT cbc.id) AS connectors,"
        " COUNT(DISTINCT cbc.charge_point_id) AS charge_points,"
        " COUNT(cbs.id) AS sessions,"
        " COALESCE(SUM(cbs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cbs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(cbs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT cbs.customer_id) AS customers"
        " FROM connectors cbc LEFT JOIN sessions cbs ON cbs.connector_id = cbc.id AND"
        " cbs.status = 'completed' AND cbs.ended_at >= ? AND cbs.ended_at < ?"
        " GROUP BY cable_band ORDER BY connectors DESC, cable_band", cabss_bounds).fetchall()
    cabss_total = sum(int(r["sessions"]) for r in cabss_source)
    cabss_rows = band_rows(cabss_source, key="cable_band",
                           labels=("unknown", "under_5m", "5_to_9m", "10_plus_m"),
                           ints=("connectors", "charge_points", "sessions", "energy_mwh",
                               "amount_cents", "idle_minutes", "customers"))
    for cabss_entry in cabss_rows:
        cabss_entry["sessions_per_connector_milli"] = average_milli_or_zero(
            as_int(cabss_entry, "sessions"), as_int(cabss_entry, "connectors"))
        cabss_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(cabss_entry, "energy_mwh"), as_int(cabss_entry, "sessions"))
        cabss_entry["session_share_permille"] = permille_of(
            as_int(cabss_entry, "sessions"), cabss_total)
    return {
        "period": period_pair(cabss_start, cabss_end), "bands": cabss_rows,
        "connectors": sum(as_int(r, "connectors") for r in cabss_rows),
        "sessions": sum(as_int(r, "sessions") for r in cabss_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in cabss_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in cabss_rows),
    }


def site_grid_band_faults(conn: sqlite3.Connection,
                          gridflt_start: date, gridflt_end: date) -> Record:
    """Faults by site grid capacity band in a period.

    Big grid connections host more chargers, so raw fault counts
    follow size. Banding sites by grid capacity and counting faults
    per site inside each band shows whether large sites fail more
    often or merely host more kit.
    """
    gridflt_bounds = period_bounds(gridflt_start, gridflt_end)
    gridflt_source = conn.execute(
        "SELECT CASE WHEN gbs.grid_capacity_kw < 200 THEN 'under_200kw' WHEN"
        " gbs.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN gbs.grid_capacity_kw < 1000"
        " THEN '500_to_999kw' ELSE '1000_plus_kw' END AS grid_band,"
        " COUNT(DISTINCT gbs.id) AS sites,"
        " COUNT(DISTINCT gbp.id) AS charge_points,"
        " COUNT(gbf.id) AS faults,"
        " COALESCE(SUM(gbf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(gbf.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(gbf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(gbf.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM sites gbs LEFT JOIN charge_points gbp ON gbp.site_id = gbs.id LEFT JOIN"
        " faults gbf ON gbf.charge_point_id = gbp.id AND gbf.reported_at >= ? AND"
        " gbf.reported_at < ?"
        " GROUP BY grid_band ORDER BY sites DESC, grid_band", gridflt_bounds).fetchall()
    gridflt_rows = band_rows(gridflt_source, key="grid_band",
                             labels=("under_200kw", "200_to_499kw", "500_to_999kw",
                                 "1000_plus_kw"),
                             ints=("sites", "charge_points", "faults", "severe", "critical",
                                 "open_faults", "resolved_faults"))
    for gridflt_entry in gridflt_rows:
        gridflt_entry["faults_per_site_milli"] = average_milli_or_zero(
            as_int(gridflt_entry, "faults"), as_int(gridflt_entry, "sites"))
        gridflt_entry["severe_permille"] = permille_of(
            as_int(gridflt_entry, "severe"), as_int(gridflt_entry, "faults"))
        gridflt_entry["open_permille"] = permille_of(
            as_int(gridflt_entry, "open_faults"), as_int(gridflt_entry, "faults"))
    return {
        "period": period_pair(gridflt_start, gridflt_end), "bands": gridflt_rows,
        "sites": sum(as_int(r, "sites") for r in gridflt_rows),
        "charge_points": sum(as_int(r, "charge_points") for r in gridflt_rows),
        "faults": sum(as_int(r, "faults") for r in gridflt_rows),
        "severe": sum(as_int(r, "severe") for r in gridflt_rows),
    }


def charge_point_firmware_faults(conn: sqlite3.Connection,
                                 fwflt_start: date, fwflt_end: date) -> Record:
    """Faults by charge point firmware in a period.

    A firmware release that doubles faults hides inside the estate
    total until most chargers run it. Faults per charge point by
    firmware version catches a bad release while it is still a
    minority of the fleet.
    """
    fwflt_bounds = period_bounds(fwflt_start, fwflt_end)
    fwflt_source = conn.execute(
        "SELECT COALESCE(fwc.firmware_version, 'unknown') AS firmware_version,"
        " COUNT(DISTINCT fwc.id) AS charge_points,"
        " COUNT(DISTINCT fwc.site_id) AS sites,"
        " COUNT(DISTINCT fwc.vendor) AS vendors,"
        " COUNT(fwf.id) AS faults,"
        " COALESCE(SUM(fwf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fwf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(fwf.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM charge_points fwc LEFT JOIN faults fwf ON fwf.charge_point_id = fwc.id AND"
        " fwf.reported_at >= ? AND fwf.reported_at < ?"
        " GROUP BY firmware_version ORDER BY charge_points DESC, firmware_version",
        fwflt_bounds).fetchall()
    fwflt_rows = label_rows(fwflt_source,
                            ints=("charge_points", "sites", "vendors", "faults", "severe",
                                "open_faults", "resolved_faults"), strs=("firmware_version",))
    for fwflt_entry in fwflt_rows:
        fwflt_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(fwflt_entry, "faults"), as_int(fwflt_entry, "charge_points"))
        fwflt_entry["severe_permille"] = permille_of(
            as_int(fwflt_entry, "severe"), as_int(fwflt_entry, "faults"))
        fwflt_entry["open_permille"] = permille_of(
            as_int(fwflt_entry, "open_faults"), as_int(fwflt_entry, "faults"))
    return {
        "period": period_pair(fwflt_start, fwflt_end), "versions": fwflt_rows,
        "charge_points": sum(as_int(r, "charge_points") for r in fwflt_rows),
        "faults": sum(as_int(r, "faults") for r in fwflt_rows),
        "severe": sum(as_int(r, "severe") for r in fwflt_rows),
        "open_faults": sum(as_int(r, "open_faults") for r in fwflt_rows),
    }


def connector_status_reservations(conn: sqlite3.Connection,
                                  cnres_start: date, cnres_end: date) -> Record:
    """Reservations by current connector status in a period.

    Bookings made against a connector that is now faulted will not be
    honoured, whatever the reservation book says. Grouping
    reservations by the connector's current status shows how much
    booked demand sits on plugs that cannot serve it.
    """
    cnres_bounds = period_bounds(cnres_start, cnres_end)
    cnres_source = conn.execute(
        "SELECT csc.status AS connector_status,"
        " COUNT(DISTINCT csc.id) AS connectors,"
        " COUNT(csr.id) AS reservations,"
        " COALESCE(SUM(csr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(csr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(csr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(csr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(csr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT csr.customer_id) AS customers"
        " FROM connectors csc LEFT JOIN reservations csr ON csr.connector_id = csc.id AND"
        " csr.starts_at >= ? AND csr.starts_at < ?"
        " GROUP BY connector_status ORDER BY connectors DESC, connector_status",
        cnres_bounds).fetchall()
    cnres_rows = band_rows(cnres_source, key="connector_status",
                           labels=("available", "charging", "reserved", "faulted", "offline"),
                           ints=("connectors", "reservations", "completed", "booked",
                               "no_show", "cancelled", "hold_fees_cents", "customers"))
    for cnres_entry in cnres_rows:
        cnres_entry["no_show_permille"] = permille_of(
            as_int(cnres_entry, "no_show"), as_int(cnres_entry, "reservations"))
        cnres_entry["completion_permille"] = permille_of(
            as_int(cnres_entry, "completed"), as_int(cnres_entry, "reservations"))
        cnres_entry["reservations_per_connector_milli"] = average_milli_or_zero(
            as_int(cnres_entry, "reservations"), as_int(cnres_entry, "connectors"))
    return {
        "period": period_pair(cnres_start, cnres_end), "statuses": cnres_rows,
        "connectors": sum(as_int(r, "connectors") for r in cnres_rows),
        "reservations": sum(as_int(r, "reservations") for r in cnres_rows),
        "hold_fees_cents": sum(as_int(r, "hold_fees_cents") for r in cnres_rows),
    }
