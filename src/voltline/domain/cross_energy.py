"""Cross-energy reports: meter energy against estate."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
from voltline.money import average_milli_or_zero, average_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def meter_power_band_sessions(conn: sqlite3.Connection,
                              mpband_start: date, mpband_end: date) -> Record:
    """Meter readings by delivered power band in a period.

    Nameplate power says what a plug could deliver; meter samples say
    what it did. Banding readings by delivered power, unknown power
    apart, shows whether rapid plugs spend their lives delivering
    rapid power.
    """
    mpband_bounds = period_bounds(mpband_start, mpband_end)
    mpband_source = conn.execute(
        "SELECT CASE WHEN mpr.power_kw_milli IS NULL THEN 'unknown' WHEN mpr.power_kw_milli"
        " < 7000 THEN 'under_7kw' WHEN mpr.power_kw_milli < 22000 THEN '7_to_21kw' WHEN"
        " mpr.power_kw_milli < 50000 THEN '22_to_49kw' ELSE '50_plus_kw' END AS power_band,"
        " COUNT(*) AS readings,"
        " COUNT(DISTINCT mpr.session_id) AS sessions,"
        " COUNT(DISTINCT mps.customer_id) AS customers,"
        " COUNT(DISTINCT mps.connector_id) AS connectors,"
        " COALESCE(MAX(mpr.meter_mwh) - MIN(mpr.meter_mwh), 0) AS meter_span_mwh,"
        " COALESCE(MAX(mpr.power_kw_milli), 0) AS max_power_kw_milli,"
        " COALESCE(MIN(mpr.power_kw_milli), 0) AS min_power_kw_milli,"
        " COALESCE(SUM(mpr.power_kw_milli), 0) AS power_kw_milli_total"
        " FROM meter_readings mpr JOIN sessions mps ON mps.id = mpr.session_id"
        " WHERE mpr.recorded_at >= ? AND mpr.recorded_at < ?"
        " GROUP BY power_band ORDER BY readings DESC, power_band", mpband_bounds).fetchall()
    mpband_total = sum(int(r["readings"]) for r in mpband_source)
    mpband_rows = band_rows(mpband_source, key="power_band",
                            labels=("unknown", "under_7kw", "7_to_21kw", "22_to_49kw",
                                "50_plus_kw"),
                            ints=("readings", "sessions", "customers", "connectors",
                                "meter_span_mwh", "max_power_kw_milli", "min_power_kw_milli",
                                "power_kw_milli_total"))
    for mpband_entry in mpband_rows:
        mpband_entry["reading_share_permille"] = permille_of(
            as_int(mpband_entry, "readings"), mpband_total)
        mpband_entry["readings_per_session_milli"] = average_milli_or_zero(
            as_int(mpband_entry, "readings"), as_int(mpband_entry, "sessions"))
        mpband_entry["average_power_kw_milli"] = average_or_zero(
            as_int(mpband_entry, "power_kw_milli_total"), as_int(mpband_entry, "readings"))
    return {
        "period": period_pair(mpband_start, mpband_end), "bands": mpband_rows,
        **totals_of(mpband_rows, ("readings",)),
    }


def session_duration_band_meter_readings(conn: sqlite3.Connection,
                                         durmeter_start: date, durmeter_end: date) -> Record:
    """Meter readings by completed session duration band in a period.

    Short sessions with dense meter samples and long sessions with
    none are both telemetry smells. Banding completed sessions by
    duration and counting readings inside each band shows where the
    meter record is thin.
    """
    durmeter_bounds = period_bounds(durmeter_start, durmeter_end)
    durmeter_source = conn.execute(
        "SELECT CASE WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * 1440 < 30"
        " THEN 'under_30m' WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * 1440"
        " < 60 THEN '30_to_59m' WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) *"
        " 1440 < 120 THEN '60_to_119m' ELSE '120_plus_m' END AS duration_band,"
        " COUNT(DISTINCT dms.id) AS sessions,"
        " COUNT(dmr.id) AS readings,"
        " COALESCE(SUM(dmr.power_kw_milli IS NOT NULL), 0) AS readings_with_power,"
        " COUNT(DISTINCT dms.customer_id) AS customers,"
        " COUNT(DISTINCT dms.connector_id) AS connectors,"
        " COALESCE(MAX(dmr.power_kw_milli), 0) AS max_power_kw_milli,"
        " COALESCE(MAX(dmr.meter_mwh) - MIN(dmr.meter_mwh), 0) AS meter_span_mwh"
        " FROM sessions dms LEFT JOIN meter_readings dmr ON dmr.session_id = dms.id"
        " WHERE dms.status = 'completed' AND dms.ended_at >= ? AND dms.ended_at < ?"
        " GROUP BY duration_band ORDER BY sessions DESC, duration_band",
        durmeter_bounds).fetchall()
    durmeter_total = sum(int(r["sessions"]) for r in durmeter_source)
    durmeter_rows = band_rows(durmeter_source, key="duration_band",
                              labels=("under_30m", "30_to_59m", "60_to_119m", "120_plus_m"),
                              ints=("sessions", "readings", "readings_with_power", "customers",
                                  "connectors", "max_power_kw_milli", "meter_span_mwh"))
    for durmeter_entry in durmeter_rows:
        durmeter_entry["readings_per_session_milli"] = average_milli_or_zero(
            as_int(durmeter_entry, "readings"), as_int(durmeter_entry, "sessions"))
        durmeter_entry["powered_reading_permille"] = permille_of(
            as_int(durmeter_entry, "readings_with_power"), as_int(durmeter_entry, "readings"))
        durmeter_entry["session_share_permille"] = permille_of(
            as_int(durmeter_entry, "sessions"), durmeter_total)
    return {
        "period": period_pair(durmeter_start, durmeter_end), "bands": durmeter_rows,
        **totals_of(durmeter_rows, ("sessions", "readings", "readings_with_power")),
    }


def connector_power_band_meter_readings(conn: sqlite3.Connection,
                                        cpmeter_start: date, cpmeter_end: date) -> Record:
    """Meter readings by connector nameplate power band in a period.

    Delivered power only means something against the nameplate it came
    from. Readings grouped by connector power band show whether big
    plugs deliver big power or merely host small sessions at rapid
    prices.
    """
    cpmeter_bounds = period_bounds(cpmeter_start, cpmeter_end)
    cpmeter_source = conn.execute(
        "SELECT CASE WHEN cpc.max_power_kw < 22 THEN 'under_22kw' WHEN cpc.max_power_kw < 50"
        " THEN '22_to_49kw' WHEN cpc.max_power_kw < 150 THEN '50_to_149kw' ELSE"
        " '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT cpc.id) AS connectors,"
        " COUNT(DISTINCT cps.id) AS sessions,"
        " COUNT(cpr.id) AS readings,"
        " COALESCE(SUM(cpr.power_kw_milli IS NOT NULL), 0) AS readings_with_power,"
        " COALESCE(MAX(cpr.power_kw_milli), 0) AS max_power_kw_milli,"
        " COALESCE(SUM(cpr.power_kw_milli), 0) AS power_kw_milli_total,"
        " COUNT(DISTINCT cps.customer_id) AS customers"
        " FROM connectors cpc LEFT JOIN sessions cps ON cps.connector_id = cpc.id AND"
        " cps.status = 'completed' AND cps.ended_at >= ? AND cps.ended_at < ? LEFT JOIN"
        " meter_readings cpr ON cpr.session_id = cps.id"
        " GROUP BY power_band ORDER BY connectors DESC, power_band", cpmeter_bounds).fetchall()
    cpmeter_total = sum(int(r["sessions"]) for r in cpmeter_source)
    cpmeter_rows = band_rows(cpmeter_source, key="power_band",
                             labels=("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw"),
                             ints=("connectors", "sessions", "readings", "readings_with_power",
                                 "max_power_kw_milli", "power_kw_milli_total", "customers"))
    for cpmeter_entry in cpmeter_rows:
        cpmeter_entry["readings_per_session_milli"] = average_milli_or_zero(
            as_int(cpmeter_entry, "readings"), as_int(cpmeter_entry, "sessions"))
        cpmeter_entry["average_power_kw_milli"] = average_or_zero(
            as_int(cpmeter_entry, "power_kw_milli_total"),
            as_int(cpmeter_entry, "readings_with_power"))
        cpmeter_entry["session_share_permille"] = permille_of(
            as_int(cpmeter_entry, "sessions"), cpmeter_total)
    return {
        "period": period_pair(cpmeter_start, cpmeter_end), "bands": cpmeter_rows,
        **totals_of(cpmeter_rows, ("connectors", "sessions", "readings")),
    }


def site_country_faults(conn: sqlite3.Connection, ctryflt_start: date, ctryflt_end: date) -> Record:
    """Faults by site country in a period.

    Support cover, spares and grid rules differ by country, so a fault
    backlog pooled across borders hides the country that cannot clear
    it. Faults by site country, unknown country apart, keeps each
    queue visible.
    """
    ctryflt_bounds = period_bounds(ctryflt_start, ctryflt_end)
    ctryflt_source = conn.execute(
        "SELECT COALESCE(cts.country_code, 'unknown') AS country_code,"
        " COUNT(DISTINCT cts.id) AS sites,"
        " COUNT(DISTINCT ctp.id) AS charge_points,"
        " COUNT(ctf.id) AS faults,"
        " COALESCE(SUM(ctf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(ctf.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(ctf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(ctf.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM sites cts LEFT JOIN charge_points ctp ON ctp.site_id = cts.id LEFT JOIN"
        " faults ctf ON ctf.charge_point_id = ctp.id AND ctf.reported_at >= ? AND"
        " ctf.reported_at < ?"
        " GROUP BY country_code ORDER BY sites DESC, country_code", ctryflt_bounds).fetchall()
    ctryflt_rows = label_rows(ctryflt_source,
                              ints=("sites", "charge_points", "faults", "severe", "critical",
                                  "open_faults", "resolved_faults"), strs=("country_code",))
    for ctryflt_entry in ctryflt_rows:
        ctryflt_entry["faults_per_site_milli"] = average_milli_or_zero(
            as_int(ctryflt_entry, "faults"), as_int(ctryflt_entry, "sites"))
        ctryflt_entry["severe_permille"] = permille_of(
            as_int(ctryflt_entry, "severe"), as_int(ctryflt_entry, "faults"))
        ctryflt_entry["open_permille"] = permille_of(
            as_int(ctryflt_entry, "open_faults"), as_int(ctryflt_entry, "faults"))
    return {
        "period": period_pair(ctryflt_start, ctryflt_end), "countries": ctryflt_rows,
        **totals_of(ctryflt_rows, ("sites", "charge_points", "faults", "severe")),
    }


def charge_point_age_band_faults(conn: sqlite3.Connection, today: date) -> Record:
    """Faults by charge point age band as of a date as of a date.

    Old chargers fault for wear, new chargers fault for teething, and
    the fixes differ. Banding charge points by installed age from a
    stated date, unknown install dates apart, separates the two
    failure populations.
    """
    ageflt_source = conn.execute(
        "SELECT CASE WHEN agc.installed_on IS NULL THEN 'unknown' WHEN agc.installed_on >="
        " date(?, '-1 year') THEN 'under_1y' WHEN agc.installed_on >= date(?, '-3 years')"
        " THEN '1_to_3y' ELSE 'over_3y' END AS age_band,"
        " COUNT(DISTINCT agc.id) AS charge_points,"
        " COUNT(DISTINCT agc.site_id) AS sites,"
        " COUNT(DISTINCT agc.vendor) AS vendors,"
        " COUNT(agf.id) AS faults,"
        " COALESCE(SUM(agf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(agf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(agf.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM charge_points agc LEFT JOIN faults agf ON agf.charge_point_id = agc.id"
        " GROUP BY age_band ORDER BY charge_points DESC, age_band",
        (today.isoformat(), today.isoformat())).fetchall()
    ageflt_rows = band_rows(ageflt_source, key="age_band",
                            labels=("unknown", "under_1y", "1_to_3y", "over_3y"),
                            ints=("charge_points", "sites", "vendors", "faults", "severe",
                                "open_faults", "resolved_faults"))
    for ageflt_entry in ageflt_rows:
        ageflt_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(ageflt_entry, "faults"), as_int(ageflt_entry, "charge_points"))
        ageflt_entry["severe_permille"] = permille_of(
            as_int(ageflt_entry, "severe"), as_int(ageflt_entry, "faults"))
        ageflt_entry["open_permille"] = permille_of(
            as_int(ageflt_entry, "open_faults"), as_int(ageflt_entry, "faults"))
    return {
        "today": today.isoformat(), "bands": ageflt_rows,
        **totals_of(ageflt_rows, ("charge_points", "faults", "severe", "open_faults")),
    }


def vehicle_battery_band_meter_readings(conn: sqlite3.Connection,
                                        battmeter_start: date, battmeter_end: date) -> Record:
    """Meter readings by vehicle battery size band in a period.

    Big-battery cars should show longer, denser meter trails; when
    they do not, telemetry is dropping. Readings by battery band, no-
    vehicle sessions apart, shows where the trail thins against
    expectation.
    """
    battmeter_bounds = period_bounds(battmeter_start, battmeter_end)
    battmeter_source = conn.execute(
        "SELECT CASE WHEN bms.vehicle_id IS NULL THEN 'no_vehicle' WHEN"
        " bmv.battery_capacity_kwh < 40 THEN 'under_40kwh' WHEN bmv.battery_capacity_kwh <"
        " 70 THEN '40_to_69kwh' ELSE '70_plus_kwh' END AS battery_band,"
        " COUNT(DISTINCT bms.id) AS sessions,"
        " COUNT(bmr.id) AS readings,"
        " COALESCE(SUM(bmr.power_kw_milli IS NOT NULL), 0) AS readings_with_power,"
        " COUNT(DISTINCT bms.vehicle_id) AS vehicles,"
        " COUNT(DISTINCT bms.customer_id) AS customers,"
        " COALESCE(MAX(bmr.power_kw_milli), 0) AS max_power_kw_milli,"
        " COALESCE(MAX(bmr.meter_mwh) - MIN(bmr.meter_mwh), 0) AS meter_span_mwh"
        " FROM sessions bms LEFT JOIN vehicles bmv ON bmv.id = bms.vehicle_id LEFT JOIN"
        " meter_readings bmr ON bmr.session_id = bms.id"
        " WHERE bms.status = 'completed' AND bms.ended_at >= ? AND bms.ended_at < ?"
        " GROUP BY battery_band ORDER BY sessions DESC, battery_band",
        battmeter_bounds).fetchall()
    battmeter_total = sum(int(r["sessions"]) for r in battmeter_source)
    battmeter_rows = band_rows(battmeter_source, key="battery_band",
                               labels=("no_vehicle", "under_40kwh", "40_to_69kwh",
                                   "70_plus_kwh"),
                               ints=("sessions", "readings", "readings_with_power", "vehicles",
                                   "customers", "max_power_kw_milli", "meter_span_mwh"))
    for battmeter_entry in battmeter_rows:
        battmeter_entry["readings_per_session_milli"] = average_milli_or_zero(
            as_int(battmeter_entry, "readings"), as_int(battmeter_entry, "sessions"))
        battmeter_entry["powered_reading_permille"] = permille_of(
            as_int(battmeter_entry, "readings_with_power"), as_int(battmeter_entry, "readings"))
        battmeter_entry["session_share_permille"] = permille_of(
            as_int(battmeter_entry, "sessions"), battmeter_total)
    return {
        "period": period_pair(battmeter_start, battmeter_end), "bands": battmeter_rows,
        **totals_of(battmeter_rows, ("sessions", "readings", "vehicles")),
    }
