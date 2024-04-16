"""Cross-site reports: estate attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CABLE_BANDS,
    GRID_BANDS,
    band_report,
    label_report,
)
from voltline.specs_network import CONNECTOR_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_timezone_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site timezone in a period.

    Tariff bands and idle rules run on local time, so a site with no
    timezone set prices against an assumption. Counting sessions by
    timezone, unset apart, shows how much charging depends on that
    assumption.
    """
    return label_report(conn, "SELECT COALESCE(sz.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT sz.id) AS sites, COUNT(DISTINCT szp.id) AS charge_points, "
        "COUNT(DISTINCT szc.id) AS connectors, COUNT(szs.id) AS sessions, "
        "COALESCE(SUM(szs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(szs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(szs.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT szs.customer_id) AS customers FROM sites sz JOIN charge_points szp "
        "ON szp.site_id = sz.id JOIN connectors szc ON szc.charge_point_id = szp.id LEFT "
        "JOIN sessions szs ON szs.connector_id = szc.id AND szs.status = 'completed' AND "
        "szs.ended_at >= ? AND szs.ended_at < ? GROUP BY timezone ORDER BY sites DESC, "
        "timezone",
        period_bounds(start, end), rows_key="timezones", strs=("timezone", ), totals=("sites",
        "sessions", "energy_mwh", "amount_cents"), period=(start, end), ints=("sites",
        "charge_points", "connectors", "sessions", "energy_mwh", "amount_cents", "idle_minutes",
        "customers"), derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
        ("sessions_per_site_milli", "avg_milli", "sessions", "sites")))


def charge_point_vendor_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by charger vendor in a period.

    Fault counts by vendor say who breaks; sessions by vendor say who
    carries the load, and the two together give a failure rate per
    unit of use instead of a raw league table that punishes the
    biggest fleet.
    """
    return label_report(conn, "SELECT COALESCE(vcp.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vcp.id) AS charge_points, COUNT(DISTINCT vcn.id) AS connectors, "
        "COUNT(DISTINCT vcp.site_id) AS sites, COUNT(vss.id) AS sessions, "
        "COALESCE(SUM(vss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vss.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vss.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT vss.customer_id) AS customers FROM charge_points vcp JOIN "
        "connectors vcn ON vcn.charge_point_id = vcp.id LEFT JOIN sessions vss ON "
        "vss.connector_id = vcn.id AND vss.status = 'completed' AND vss.ended_at >= ? AND "
        "vss.ended_at < ? GROUP BY vendor ORDER BY charge_points DESC, vendor",
        period_bounds(start, end), rows_key="vendors", strs=("vendor", ),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"), period=(start, end),
        ints=("charge_points", "connectors", "sites", "sessions", "energy_mwh", "amount_cents",
        "idle_minutes", "customers"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
        ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points")))


def connector_cable_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by connector cable length band in a period.

    Short cables force awkward parking and failed plugs, but only
    usage shows whether drivers avoid them or suffer them. Sessions by
    cable band, unknown length apart, separates a hardware problem
    from a data problem.
    """
    return band_report(conn, "SELECT CASE WHEN cbc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cbc.cable_length_m < 5 THEN 'under_5m' WHEN cbc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cbc.id) AS "
        "connectors, COUNT(DISTINCT cbc.charge_point_id) AS charge_points, COUNT(cbs.id) AS "
        "sessions, COALESCE(SUM(cbs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cbs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(cbs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "cbs.customer_id) AS customers FROM connectors cbc LEFT JOIN sessions cbs ON "
        "cbs.connector_id = cbc.id AND cbs.status = 'completed' AND cbs.ended_at >= ? AND "
        "cbs.ended_at < ? GROUP BY cable_band ORDER BY connectors DESC, cable_band",
        period_bounds(start, end), rows_key="bands", key="cable_band", labels=CABLE_BANDS,
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"), period=(start, end),
        ints=("connectors", "charge_points", "sessions", "energy_mwh", "amount_cents",
        "idle_minutes", "customers"),
        derived=(("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
        ("session_share_permille", "share", "sessions", "sessions")))


def site_grid_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site grid capacity band in a period.

    Big grid connections host more chargers, so raw fault counts
    follow size. Banding sites by grid capacity and counting faults
    per site inside each band shows whether large sites fail more
    often or merely host more kit.
    """
    return band_report(conn, "SELECT CASE WHEN gbs.grid_capacity_kw < 200 THEN 'under_200kw' "
        "WHEN gbs.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN gbs.grid_capacity_kw < "
        "1000 THEN '500_to_999kw' ELSE '1000_plus_kw' END AS grid_band, COUNT(DISTINCT "
        "gbs.id) AS sites, COUNT(DISTINCT gbp.id) AS charge_points, COUNT(gbf.id) AS "
        "faults, COALESCE(SUM(gbf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(gbf.severity = 'critical'), 0) AS critical, COALESCE(SUM(gbf.status "
        "IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults, "
        "COALESCE(SUM(gbf.status IN ('resolved', 'closed')), 0) AS resolved_faults FROM "
        "sites gbs LEFT JOIN charge_points gbp ON gbp.site_id = gbs.id LEFT JOIN faults gbf "
        "ON gbf.charge_point_id = gbp.id AND gbf.reported_at >= ? AND gbf.reported_at < ? "
        "GROUP BY grid_band ORDER BY sites DESC, grid_band",
        period_bounds(start, end), rows_key="bands", key="grid_band", labels=GRID_BANDS,
        totals=("sites", "charge_points", "faults", "severe"), period=(start, end),
        ints=("sites", "charge_points", "faults", "severe", "critical", "open_faults",
        "resolved_faults"), derived=(("faults_per_site_milli", "avg_milli", "faults", "sites"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")))


def charge_point_firmware_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by charge point firmware in a period.

    A firmware release that doubles faults hides inside the estate
    total until most chargers run it. Faults per charge point by
    firmware version catches a bad release while it is still a
    minority of the fleet.
    """
    return label_report(conn, "SELECT COALESCE(fwc.firmware_version, 'unknown') AS "
        "firmware_version, COUNT(DISTINCT fwc.id) AS charge_points, COUNT(DISTINCT "
        "fwc.site_id) AS sites, COUNT(DISTINCT fwc.vendor) AS vendors, COUNT(fwf.id) AS "
        "faults, COALESCE(SUM(fwf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(fwf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(fwf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM charge_points fwc LEFT JOIN faults fwf ON fwf.charge_point_id "
        "= fwc.id AND fwf.reported_at >= ? AND fwf.reported_at < ? GROUP BY "
        "firmware_version ORDER BY charge_points DESC, firmware_version",
        period_bounds(start, end), rows_key="versions", strs=("firmware_version", ),
        totals=("charge_points", "faults", "severe", "open_faults"), period=(start, end),
        ints=("charge_points", "sites", "vendors", "faults", "severe", "open_faults",
        "resolved_faults"),
        derived=(("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")))


def connector_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by current connector status in a period.

    Bookings made against a connector that is now faulted will not be
    honoured, whatever the reservation book says. Grouping
    reservations by the connector's current status shows how much
    booked demand sits on plugs that cannot serve it.
    """
    return band_report(conn, "SELECT csc.status AS connector_status, COUNT(DISTINCT csc.id) "
        "AS connectors, COUNT(csr.id) AS reservations, COALESCE(SUM(csr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(csr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(csr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(csr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(csr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT csr.customer_id) AS customers FROM connectors csc "
        "LEFT JOIN reservations csr ON csr.connector_id = csc.id AND csr.starts_at >= ? AND "
        "csr.starts_at < ? GROUP BY connector_status ORDER BY connectors DESC, "
        "connector_status",
        period_bounds(start, end), rows_key="statuses", key="connector_status",
        labels=CONNECTOR_STATUSES, totals=("connectors", "reservations", "hold_fees_cents"),
        period=(start, end), ints=("connectors", "reservations", "completed", "booked",
        "no_show", "cancelled", "hold_fees_cents", "customers"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
        ("completion_permille", "permille", "completed", "reservations"),
        ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors")))
