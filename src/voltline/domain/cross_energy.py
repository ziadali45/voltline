"""Cross-energy reports: meter energy against estate."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    POWER_BANDS,
    band_report,
    label_report,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def meter_power_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by delivered power band in a period.

    Nameplate power says what a plug could deliver; meter samples say
    what it did. Banding readings by delivered power, unknown power
    apart, shows whether rapid plugs spend their lives delivering
    rapid power.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN mpr.power_kw_milli IS NULL THEN 'unknown' WHEN mpr.power_kw_milli "
        "< 7000 THEN 'under_7kw' WHEN mpr.power_kw_milli < 22000 THEN '7_to_21kw' WHEN "
        "mpr.power_kw_milli < 50000 THEN '22_to_49kw' ELSE '50_plus_kw' END AS power_band, "
        "COUNT(*) AS readings, COUNT(DISTINCT mpr.session_id) AS sessions, COUNT(DISTINCT "
        "mps.customer_id) AS customers, COUNT(DISTINCT mps.connector_id) AS connectors, "
        "COALESCE(MAX(mpr.meter_mwh) - MIN(mpr.meter_mwh), 0) AS meter_span_mwh, "
        "COALESCE(MAX(mpr.power_kw_milli), 0) AS max_power_kw_milli, "
        "COALESCE(MIN(mpr.power_kw_milli), 0) AS min_power_kw_milli, "
        "COALESCE(SUM(mpr.power_kw_milli), 0) AS power_kw_milli_total FROM meter_readings "
        "mpr JOIN sessions mps ON mps.id = mpr.session_id WHERE mpr.recorded_at >= ? AND "
        "mpr.recorded_at < ? GROUP BY power_band ORDER BY readings DESC, power_band",
        period_bounds(start, end), rows_key="bands", key="power_band",
        labels=("unknown", "under_7kw", "7_to_21kw", "22_to_49kw", "50_plus_kw"),
        ints=("readings", "sessions", "customers", "connectors", "meter_span_mwh",
            "max_power_kw_milli", "min_power_kw_milli", "power_kw_milli_total"),
        derived=(("reading_share_permille", "share", "readings", "readings"),
                 ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
                 ("average_power_kw_milli", "avg", "power_kw_milli_total", "readings")),
        totals=("readings",), period=(start, end))


def session_duration_band_meter_readings(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Meter readings by completed session duration band in a period.

    Short sessions with dense meter samples and long sessions with
    none are both telemetry smells. Banding completed sessions by
    duration and counting readings inside each band shows where the
    meter record is thin.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * 1440 < 30 "
        "THEN 'under_30m' WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * 1440 "
        "< 60 THEN '30_to_59m' WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * "
        "1440 < 120 THEN '60_to_119m' ELSE '120_plus_m' END AS duration_band, "
        "COUNT(DISTINCT dms.id) AS sessions, COUNT(dmr.id) AS readings, "
        "COALESCE(SUM(dmr.power_kw_milli IS NOT NULL), 0) AS readings_with_power, "
        "COUNT(DISTINCT dms.customer_id) AS customers, COUNT(DISTINCT dms.connector_id) AS "
        "connectors, COALESCE(MAX(dmr.power_kw_milli), 0) AS max_power_kw_milli, "
        "COALESCE(MAX(dmr.meter_mwh) - MIN(dmr.meter_mwh), 0) AS meter_span_mwh FROM "
        "sessions dms LEFT JOIN meter_readings dmr ON dmr.session_id = dms.id WHERE "
        "dms.status = 'completed' AND dms.ended_at >= ? AND dms.ended_at < ? GROUP BY "
        "duration_band ORDER BY sessions DESC, duration_band",
        period_bounds(start, end), rows_key="bands", key="duration_band",
        labels=("under_30m", "30_to_59m", "60_to_119m", "120_plus_m"),
        ints=("sessions", "readings", "readings_with_power", "customers", "connectors",
            "max_power_kw_milli", "meter_span_mwh"),
        derived=(("readings_per_session_milli", "avg_milli", "readings", "sessions"),
                 ("powered_reading_permille", "permille", "readings_with_power", "readings"),
                 ("session_share_permille", "share", "sessions", "sessions")),
        totals=("sessions", "readings", "readings_with_power"), period=(start, end))


def connector_power_band_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by connector nameplate power band in a period.

    Delivered power only means something against the nameplate it came
    from. Readings grouped by connector power band show whether big
    plugs deliver big power or merely host small sessions at rapid
    prices.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cpc.max_power_kw < 22 THEN 'under_22kw' WHEN cpc.max_power_kw < "
        "50 THEN '22_to_49kw' WHEN cpc.max_power_kw < 150 THEN '50_to_149kw' ELSE "
        "'150_plus_kw' END AS power_band, COUNT(DISTINCT cpc.id) AS connectors, "
        "COUNT(DISTINCT cps.id) AS sessions, COUNT(cpr.id) AS readings, "
        "COALESCE(SUM(cpr.power_kw_milli IS NOT NULL), 0) AS readings_with_power, "
        "COALESCE(MAX(cpr.power_kw_milli), 0) AS max_power_kw_milli, "
        "COALESCE(SUM(cpr.power_kw_milli), 0) AS power_kw_milli_total, COUNT(DISTINCT "
        "cps.customer_id) AS customers FROM connectors cpc LEFT JOIN sessions cps ON "
        "cps.connector_id = cpc.id AND cps.status = 'completed' AND cps.ended_at >= ? AND "
        "cps.ended_at < ? LEFT JOIN meter_readings cpr ON cpr.session_id = cps.id GROUP BY "
        "power_band ORDER BY connectors DESC, power_band",
        period_bounds(start, end), rows_key="bands", key="power_band",
        labels=POWER_BANDS,
        ints=("connectors", "sessions", "readings", "readings_with_power", "max_power_kw_milli",
            "power_kw_milli_total", "customers"),
        derived=(("readings_per_session_milli", "avg_milli", "readings", "sessions"),
                 ("average_power_kw_milli", "avg", "power_kw_milli_total", "readings_with_power"),
                 ("session_share_permille", "share", "sessions", "sessions")),
        totals=("connectors", "sessions", "readings"), period=(start, end))


def site_country_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site country in a period.

    Support cover, spares and grid rules differ by country, so a fault
    backlog pooled across borders hides the country that cannot clear
    it. Faults by site country, unknown country apart, keeps each
    queue visible.
    """
    return label_report(
        conn,
        "SELECT COALESCE(cts.country_code, 'unknown') AS country_code, COUNT(DISTINCT "
        "cts.id) AS sites, COUNT(DISTINCT ctp.id) AS charge_points, COUNT(ctf.id) AS "
        "faults, COALESCE(SUM(ctf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(ctf.severity = 'critical'), 0) AS critical, COALESCE(SUM(ctf.status "
        "IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults, "
        "COALESCE(SUM(ctf.status IN ('resolved', 'closed')), 0) AS resolved_faults FROM "
        "sites cts LEFT JOIN charge_points ctp ON ctp.site_id = cts.id LEFT JOIN faults ctf "
        "ON ctf.charge_point_id = ctp.id AND ctf.reported_at >= ? AND ctf.reported_at < ? "
        "GROUP BY country_code ORDER BY sites DESC, country_code",
        period_bounds(start, end), rows_key="countries", strs=("country_code",),
        ints=("sites", "charge_points", "faults", "severe", "critical", "open_faults",
            "resolved_faults"),
        derived=(("faults_per_site_milli", "avg_milli", "faults", "sites"),
                 ("severe_permille", "permille", "severe", "faults"),
                 ("open_permille", "permille", "open_faults", "faults")),
        totals=("sites", "charge_points", "faults", "severe"), period=(start, end))


def charge_point_age_band_faults(conn: sqlite3.Connection, today: date) -> Record:
    """Faults by charge point age band as of a date as of a date.

    Old chargers fault for wear, new chargers fault for teething, and
    the fixes differ. Banding charge points by installed age from a
    stated date, unknown install dates apart, separates the two
    failure populations.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN agc.installed_on IS NULL THEN 'unknown' WHEN agc.installed_on >= "
        "date(?, '-1 year') THEN 'under_1y' WHEN agc.installed_on >= date(?, '-3 years') "
        "THEN '1_to_3y' ELSE 'over_3y' END AS age_band, COUNT(DISTINCT agc.id) AS "
        "charge_points, COUNT(DISTINCT agc.site_id) AS sites, COUNT(DISTINCT agc.vendor) AS "
        "vendors, COUNT(agf.id) AS faults, COALESCE(SUM(agf.severity IN ('high', "
        "'critical')), 0) AS severe, COALESCE(SUM(agf.status IN ('open', 'acknowledged', "
        "'in_progress')), 0) AS open_faults, COALESCE(SUM(agf.status IN ('resolved', "
        "'closed')), 0) AS resolved_faults FROM charge_points agc LEFT JOIN faults agf ON "
        "agf.charge_point_id = agc.id GROUP BY age_band ORDER BY charge_points DESC, "
        "age_band",
        (2 * (today.isoformat(),)), rows_key="bands", key="age_band",
        labels=("unknown", "under_1y", "1_to_3y", "over_3y"),
        ints=("charge_points", "sites", "vendors", "faults", "severe", "open_faults",
            "resolved_faults"),
        derived=(("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
                 ("severe_permille", "permille", "severe", "faults"),
                 ("open_permille", "permille", "open_faults", "faults")),
        totals=("charge_points", "faults", "severe", "open_faults"), today=today)


def vehicle_battery_band_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by vehicle battery size band in a period.

    Big-battery cars should show longer, denser meter trails; when
    they do not, telemetry is dropping. Readings by battery band, no-
    vehicle sessions apart, shows where the trail thins against
    expectation.
    """
    return band_report(conn, "SELECT CASE WHEN bms.vehicle_id IS NULL THEN 'no_vehicle' WHEN "
        "bmv.battery_capacity_kwh < 40 THEN 'under_40kwh' WHEN bmv.battery_capacity_kwh < "
        "70 THEN '40_to_69kwh' ELSE '70_plus_kwh' END AS battery_band, COUNT(DISTINCT "
        "bms.id) AS sessions, COUNT(bmr.id) AS readings, COALESCE(SUM(bmr.power_kw_milli IS "
        "NOT NULL), 0) AS readings_with_power, COUNT(DISTINCT bms.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT bms.customer_id) AS customers, COALESCE(MAX(bmr.power_kw_milli), 0) "
        "AS max_power_kw_milli, COALESCE(MAX(bmr.meter_mwh) - MIN(bmr.meter_mwh), 0) AS "
        "meter_span_mwh FROM sessions bms LEFT JOIN vehicles bmv ON bmv.id = bms.vehicle_id "
        "LEFT JOIN meter_readings bmr ON bmr.session_id = bms.id WHERE bms.status = "
        "'completed' AND bms.ended_at >= ? AND bms.ended_at < ? GROUP BY battery_band ORDER "
        "BY sessions DESC, battery_band",
        period_bounds(start, end), rows_key="bands", key="battery_band",
        labels=("no_vehicle", "under_40kwh", "40_to_69kwh", "70_plus_kwh"),
        ints=("sessions", "readings", "readings_with_power", "vehicles", "customers",
            "max_power_kw_milli", "meter_span_mwh"),
        derived=(("readings_per_session_milli", "avg_milli", "readings", "sessions"),
                 ("powered_reading_permille", "permille", "readings_with_power", "readings"),
                 ("session_share_permille", "share", "sessions", "sessions")),
        totals=("sessions", "readings", "vehicles"), period=(start, end))
