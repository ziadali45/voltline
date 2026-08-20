"""Cross-site reports: estate attributes against activity."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CABLE_BANDS,
    GRID_BANDS,
    NO_SHOW_RATE,
    OPEN_FAULT_RATE,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SEVERE_FAULT_RATE,
    period_bands,
    period_labels,
)
from voltline.specs_network import CONNECTOR_STATUSES
from voltline.store import Record


def site_timezone_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site timezone in a period.

    Tariff bands and idle rules run on local time, so a site with no
    timezone set prices against an assumption. Counting sessions by
    timezone, unset apart, shows how much charging depends on that
    assumption.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(sz.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT sz.id) AS sites, COUNT(DISTINCT szp.id) AS charge_points, "
        "COUNT(DISTINCT szc.id) AS connectors, COUNT(szs.id) AS sessions, "
        "COALESCE(SUM(szs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(szs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(szs.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT szs.customer_id) AS customers FROM sites sz JOIN charge_points szp "
        "ON szp.site_id = sz.id JOIN connectors szc ON szc.charge_point_id = szp.id LEFT "
        "JOIN sessions szs ON szs.connector_id = szc.id AND szs.status = 'completed' AND "
        "szs.ended_at >= ? AND szs.ended_at < ? GROUP BY timezone ORDER BY sites DESC, "
        "timezone",
        start,
        end,
        rows_key="timezones",
        strs=("timezone",),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
        ),
    )


def charge_point_vendor_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by charger vendor in a period.

    Fault counts by vendor say who breaks; sessions by vendor say who
    carries the load, and the two together give a failure rate per
    unit of use instead of a raw league table that punishes the
    biggest fleet.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(vcp.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vcp.id) AS charge_points, COUNT(DISTINCT vcn.id) AS connectors, "
        "COUNT(DISTINCT vcp.site_id) AS sites, COUNT(vss.id) AS sessions, "
        "COALESCE(SUM(vss.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(vss.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(vss.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT vss.customer_id) AS customers FROM charge_points vcp JOIN "
        "connectors vcn ON vcn.charge_point_id = vcp.id LEFT JOIN sessions vss ON "
        "vss.connector_id = vcn.id AND vss.status = 'completed' AND vss.ended_at >= ? AND "
        "vss.ended_at < ? GROUP BY vendor ORDER BY charge_points DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
            ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
        ),
    )


def connector_cable_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by connector cable length band in a period.

    Short cables force awkward parking and failed plugs, but only
    usage shows whether drivers avoid them or suffer them. Sessions by
    cable band, unknown length apart, separates a hardware problem
    from a data problem.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cbc.cable_length_m < 5 THEN 'under_5m' WHEN cbc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cbc.id) AS "
        "connectors, COUNT(DISTINCT cbc.charge_point_id) AS charge_points, COUNT(cbs.id) AS "
        "sessions, COALESCE(SUM(cbs.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(cbs.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(cbs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "cbs.customer_id) AS customers FROM connectors cbc LEFT JOIN sessions cbs ON "
        "cbs.connector_id = cbc.id AND cbs.status = 'completed' AND cbs.ended_at >= ? AND "
        "cbs.ended_at < ? GROUP BY cable_band ORDER BY connectors DESC, cable_band",
        start,
        end,
        rows_key="bands",
        key="cable_band",
        labels=CABLE_BANDS,
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "connectors",
            "charge_points",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            ("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
            SESSION_ENERGY_AVERAGE,
            SESSION_SHARE,
        ),
    )


def site_grid_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site grid capacity band in a period.

    Big grid connections host more chargers, so raw fault counts
    follow size. Banding sites by grid capacity and counting faults
    per site inside each band shows whether large sites fail more
    often or merely host more kit.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN gbs.grid_capacity_kw < 200 THEN 'under_200kw' "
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
        start,
        end,
        rows_key="bands",
        key="grid_band",
        labels=GRID_BANDS,
        totals=("sites", "charge_points", "faults", "severe"),
        ints=(
            "sites",
            "charge_points",
            "faults",
            "severe",
            "critical",
            "open_faults",
            "resolved_faults",
        ),
        derived=(
            ("faults_per_site_milli", "avg_milli", "faults", "sites"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
    )


def charge_point_firmware_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by charge point firmware in a period.

    A firmware release that doubles faults hides inside the estate
    total until most chargers run it. Faults per charge point by
    firmware version catches a bad release while it is still a
    minority of the fleet.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(fwc.firmware_version, 'unknown') AS "
        "firmware_version, COUNT(DISTINCT fwc.id) AS charge_points, COUNT(DISTINCT "
        "fwc.site_id) AS sites, COUNT(DISTINCT fwc.vendor) AS vendors, COUNT(fwf.id) AS "
        "faults, COALESCE(SUM(fwf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(fwf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(fwf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM charge_points fwc LEFT JOIN faults fwf ON fwf.charge_point_id "
        "= fwc.id AND fwf.reported_at >= ? AND fwf.reported_at < ? GROUP BY "
        "firmware_version ORDER BY charge_points DESC, firmware_version",
        start,
        end,
        rows_key="versions",
        strs=("firmware_version",),
        totals=("charge_points", "faults", "severe", "open_faults"),
        ints=(
            "charge_points",
            "sites",
            "vendors",
            "faults",
            "severe",
            "open_faults",
            "resolved_faults",
        ),
        derived=(
            ("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
    )


def connector_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by current connector status in a period.

    Bookings made against a connector that is now faulted will not be
    honoured, whatever the reservation book says. Grouping
    reservations by the connector's current status shows how much
    booked demand sits on plugs that cannot serve it.
    """
    return period_bands(
        conn,
        "SELECT csc.status AS connector_status, COUNT(DISTINCT csc.id) "
        "AS connectors, COUNT(csr.id) AS reservations, COALESCE(SUM(csr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(csr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(csr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(csr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(csr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT csr.customer_id) AS customers FROM connectors csc "
        "LEFT JOIN reservations csr ON csr.connector_id = csc.id AND csr.starts_at >= ? AND "
        "csr.starts_at < ? GROUP BY connector_status ORDER BY connectors DESC, "
        "connector_status",
        start,
        end,
        rows_key="statuses",
        key="connector_status",
        labels=CONNECTOR_STATUSES,
        totals=("connectors", "reservations", "hold_fees_cents"),
        ints=(
            "connectors",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors"),
        ),
    )


def site_city_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by site city in a period.

    Booking demand is staffed and marketed city by city, so a
    national no-show rate hides the one city whose reserved plugs
    sit idle. Reservations by site city, cityless sites apart,
    prices that local waste in hold fees.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(ctys.city, 'unknown_city') AS city, "
        "COUNT(DISTINCT ctys.id) AS sites, COUNT(DISTINCT ctyp.id) AS charge_points, "
        "COUNT(DISTINCT ctyc.id) AS connectors, COUNT(ctyr.id) AS reservations, "
        "COALESCE(SUM(ctyr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(ctyr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(ctyr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(ctyr.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(ctyr.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT ctyr.customer_id) AS customers FROM sites ctys LEFT JOIN "
        "charge_points ctyp ON ctyp.site_id = ctys.id LEFT JOIN connectors ctyc ON "
        "ctyc.charge_point_id = ctyp.id LEFT JOIN reservations ctyr ON "
        "ctyr.connector_id = ctyc.id AND ctyr.starts_at >= ? AND ctyr.starts_at < ? "
        "GROUP BY city ORDER BY sites DESC, city",
        start,
        end,
        rows_key="cities",
        strs=("city",),
        totals=("sites", "reservations", "hold_fees_cents"),
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "customers",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
        ),
        derived=(
            RESERVATION_COMPLETION,
            NO_SHOW_RATE,
            ("city_reservations_per_site_milli", "avg_milli", "reservations", "sites"),
        ),
    )


def charge_point_vendor_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs by charge point vendor in a period.

    Warranty talks need upkeep cost per make, not per site: jobs by
    vendor, vendorless points apart, show whose hardware eats the
    maintenance budget and whose estimates can be trusted.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(vmnp.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vmnp.id) AS charge_points, COUNT(DISTINCT vmnp.site_id) AS sites, "
        "COUNT(DISTINCT vmnp.model) AS models, COUNT(vmnj.id) AS jobs, "
        "COALESCE(SUM(vmnj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(vmnj.status = 'scheduled'), 0) AS scheduled_jobs, "
        "COALESCE(SUM(vmnj.status = 'cancelled'), 0) AS cancelled_jobs, "
        "COALESCE(SUM(vmnj.fault_id IS NOT NULL), 0) AS fault_linked_jobs, "
        "COALESCE(SUM(vmnj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(vmnj.actual_cost_cents), 0) AS actual_cents, "
        "COUNT(DISTINCT vmnj.technician) AS technicians FROM charge_points vmnp LEFT "
        "JOIN maintenance_jobs vmnj ON vmnj.charge_point_id = vmnp.id AND "
        "vmnj.scheduled_for >= substr(?, 1, 10) AND vmnj.scheduled_for < substr(?, 1, 10) "
        "GROUP BY vendor ORDER BY charge_points DESC, vendor",
        start,
        end,
        strs=("vendor",),
        rows_key="vendors",
        totals=("charge_points", "jobs", "estimated_cents", "actual_cents"),
        ints=(
            "charge_points",
            "sites",
            "models",
            "jobs",
            "completed_jobs",
            "scheduled_jobs",
            "cancelled_jobs",
            "fault_linked_jobs",
            "estimated_cents",
            "actual_cents",
            "technicians",
        ),
        derived=(
            ("vendor_jobs_per_point_milli", "avg_milli", "jobs", "charge_points"),
            ("vendor_job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("vendor_actual_of_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )


def connector_cable_band_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by connector cable length band in a period.

    Drivers book ahead for plugs they trust to reach the charge
    port. Reservations by cable band, unmeasured cables apart, show
    whether short cables are avoided at booking time or only
    suffered on arrival.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbrc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cbrc.cable_length_m < 5 THEN 'under_5m' WHEN cbrc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cbrc.id) AS "
        "connectors, COUNT(DISTINCT cbrc.charge_point_id) AS charge_points, "
        "COUNT(cbrr.id) AS reservations, "
        "COALESCE(SUM(cbrr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(cbrr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(cbrr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(cbrr.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(cbrr.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT cbrr.customer_id) AS customers FROM connectors cbrc LEFT JOIN "
        "reservations cbrr ON cbrr.connector_id = cbrc.id AND cbrr.starts_at >= ? AND "
        "cbrr.starts_at < ? GROUP BY cable_band ORDER BY connectors DESC, cable_band",
        start,
        end,
        key="cable_band",
        labels=CABLE_BANDS,
        rows_key="bands",
        totals=("connectors", "reservations", "hold_fees_cents"),
        ints=(
            "connectors",
            "charge_points",
            "customers",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
        ),
        derived=(
            ("cable_reservations_per_connector_milli", "avg_milli", "reservations", "connectors"),
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
        ),
    )


def site_timezone_load_events(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site timezone in a period.

    Curtailment windows are agreed in local time, so the same UTC
    cap lands in different trading hours per timezone. Load events
    by site timezone, unset apart, show which local evenings the
    grid keeps taking away.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(tzls.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT tzls.id) AS sites, COUNT(tzle.id) AS load_events, "
        "COALESCE(SUM(CAST(ROUND((julianday(tzle.ends_at) - julianday(tzle.starts_at)) "
        "* 1440) AS INTEGER)), 0) AS capped_minutes, "
        "COALESCE(SUM(tzle.cap_kw), 0) AS cap_kw_total, "
        "COALESCE(SUM(tzle.reason = 'emergency'), 0) AS emergency_events, "
        "COALESCE(SUM(tzle.status = 'scheduled'), 0) AS scheduled_events, "
        "COALESCE(SUM(tzle.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(tzle.status = 'completed'), 0) AS completed_events, "
        "COALESCE(SUM(tzle.status = 'cancelled'), 0) AS cancelled_events, "
        "COUNT(DISTINCT tzle.reason) AS reasons FROM sites tzls LEFT JOIN load_events "
        "tzle ON tzle.site_id = tzls.id AND tzle.starts_at >= ? AND tzle.starts_at < ? "
        "GROUP BY timezone ORDER BY sites DESC, timezone",
        start,
        end,
        strs=("timezone",),
        rows_key="timezones",
        totals=("sites", "load_events", "capped_minutes", "emergency_events"),
        ints=(
            "sites",
            "load_events",
            "cap_kw_total",
            "capped_minutes",
            "emergency_events",
            "scheduled_events",
            "active_events",
            "completed_events",
            "cancelled_events",
            "reasons",
        ),
        drop=("cap_kw_total",),
        derived=(
            ("timezone_events_per_site_milli", "avg_milli", "load_events", "sites"),
            ("timezone_emergency_permille", "permille", "emergency_events", "load_events"),
            ("timezone_average_cap_milli_kw", "avg_milli", "cap_kw_total", "load_events"),
            ("capped_minutes_per_event_milli", "avg_milli", "capped_minutes", "load_events"),
        ),
    )


def charge_point_model_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by charge point model in a period.

    Metering firmware ships per model, so a model that stops
    sampling mid-session leaves its sessions undefendable in a
    dispute. Readings by model, modelless points apart, name the
    hardware whose telemetry trail runs thin.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(mmrp.model, 'unknown_model') AS model, "
        "COUNT(DISTINCT mmrp.id) AS charge_points, COUNT(DISTINCT mmrc.id) AS connectors, "
        "COUNT(DISTINCT mmrp.site_id) AS sites, "
        "COUNT(DISTINCT CASE WHEN mmrr.id IS NOT NULL THEN mmrx.id END) AS "
        "sessions_with_readings, COUNT(mmrr.id) AS readings, "
        "COALESCE(SUM(mmrr.power_kw_milli IS NOT NULL), 0) AS readings_with_power, "
        "COALESCE(SUM(mmrr.power_kw_milli), 0) AS power_kw_milli_total, "
        "COALESCE(MAX(mmrr.power_kw_milli), 0) AS max_power_kw_milli FROM charge_points "
        "mmrp LEFT JOIN connectors mmrc ON mmrc.charge_point_id = mmrp.id LEFT JOIN "
        "sessions mmrx ON mmrx.connector_id = mmrc.id LEFT JOIN meter_readings mmrr ON "
        "mmrr.session_id = mmrx.id AND mmrr.recorded_at >= ? AND mmrr.recorded_at < ? "
        "GROUP BY model ORDER BY charge_points DESC, model",
        start,
        end,
        strs=("model",),
        rows_key="models",
        totals=("charge_points", "sessions_with_readings", "readings"),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "sessions_with_readings",
            "readings",
            "readings_with_power",
            "power_kw_milli_total",
            "max_power_kw_milli",
        ),
        drop=("power_kw_milli_total",),
        derived=(
            ("model_readings_per_session_milli", "avg_milli", "readings", "sessions_with_readings"),
            ("model_powered_reading_permille", "permille", "readings_with_power", "readings"),
            ("model_average_power_kw_milli", "avg", "power_kw_milli_total", "readings_with_power"),
            ("model_reading_share_permille", "share", "readings", "readings"),
        ),
    )


def site_country_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs by site country in a period.

    Technician cover and parts are contracted per country, so a
    backlog that follows one border is a contract problem, not a
    hardware one. Jobs by site country, countryless sites apart,
    separate the two.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(ctms.country_code, 'unknown_country') AS "
        "country_code, COUNT(DISTINCT ctms.id) AS sites, "
        "COUNT(DISTINCT ctmp.id) AS charge_points, COUNT(ctmj.id) AS jobs, "
        "COALESCE(SUM(ctmj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(ctmj.status = 'scheduled'), 0) AS scheduled_jobs, "
        "COALESCE(SUM(ctmj.status = 'in_progress'), 0) AS in_progress_jobs, "
        "COALESCE(SUM(ctmj.status = 'cancelled'), 0) AS cancelled_jobs, "
        "COALESCE(SUM(ctmj.fault_id IS NOT NULL), 0) AS fault_linked_jobs, "
        "COALESCE(SUM(ctmj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(ctmj.actual_cost_cents), 0) AS actual_cents, "
        "COUNT(DISTINCT ctmj.technician) AS technicians FROM sites ctms LEFT JOIN "
        "charge_points ctmp ON ctmp.site_id = ctms.id LEFT JOIN maintenance_jobs ctmj ON "
        "ctmj.charge_point_id = ctmp.id AND ctmj.scheduled_for >= substr(?, 1, 10) AND "
        "ctmj.scheduled_for < substr(?, 1, 10) GROUP BY country_code ORDER BY sites DESC, "
        "country_code",
        start,
        end,
        rows_key="countries",
        strs=("country_code",),
        totals=("sites", "jobs", "estimated_cents", "actual_cents"),
        ints=(
            "sites",
            "charge_points",
            "jobs",
            "completed_jobs",
            "scheduled_jobs",
            "in_progress_jobs",
            "cancelled_jobs",
            "fault_linked_jobs",
            "technicians",
            "estimated_cents",
            "actual_cents",
        ),
        derived=(
            ("country_jobs_per_site_milli", "avg_milli", "jobs", "sites"),
            ("country_job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("country_actual_of_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )
