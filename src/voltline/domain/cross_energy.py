"""Cross-energy reports: meter energy against estate."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    GRID_BANDS,
    OPEN_FAULT_RATE,
    POWER_BANDS,
    SESSION_SHARE,
    SEVERE_FAULT_RATE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_platform import LOAD_REASONS
from voltline.store import Record


def meter_power_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by delivered power band in a period.

    Nameplate power says what a plug could deliver; meter samples say
    what it did. Banding readings by delivered power, unknown power
    apart, shows whether rapid plugs spend their lives delivering
    rapid power.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mpr.power_kw_milli IS NULL THEN 'unknown' "
        "WHEN mpr.power_kw_milli < 7000 THEN 'under_7kw' WHEN mpr.power_kw_milli < 22000 "
        "THEN '7_to_21kw' WHEN mpr.power_kw_milli < 50000 THEN '22_to_49kw' ELSE "
        "'50_plus_kw' END AS power_band, COUNT(*) AS readings, COUNT(DISTINCT "
        "mpr.session_id) AS sessions, COUNT(DISTINCT mps.customer_id) AS customers, "
        "COUNT(DISTINCT mps.connector_id) AS connectors, COALESCE(MAX(mpr.meter_mwh) - "
        "MIN(mpr.meter_mwh), 0) AS meter_span_mwh, COALESCE(MAX(mpr.power_kw_milli), 0) AS "
        "max_power_kw_milli, COALESCE(MIN(mpr.power_kw_milli), 0) AS min_power_kw_milli, "
        "COALESCE(SUM(mpr.power_kw_milli), 0) AS power_kw_milli_total FROM meter_readings "
        "mpr JOIN sessions mps ON mps.id = mpr.session_id WHERE mpr.recorded_at >= ? AND "
        "mpr.recorded_at < ? GROUP BY power_band ORDER BY readings DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=("unknown", "under_7kw", "7_to_21kw", "22_to_49kw", "50_plus_kw"),
        ints=(
            "readings",
            "sessions",
            "customers",
            "connectors",
            "meter_span_mwh",
            "max_power_kw_milli",
            "min_power_kw_milli",
            "power_kw_milli_total",
        ),
        derived=(
            ("reading_share_permille", "share", "readings", "readings"),
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("average_power_kw_milli", "avg", "power_kw_milli_total", "readings"),
        ),
        totals=("readings",),
    )


def session_duration_band_meter_readings(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Meter readings by completed session duration band in a period.

    Short sessions with dense meter samples and long sessions with
    none are both telemetry smells. Banding completed sessions by
    duration and counting readings inside each band shows where the
    meter record is thin.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (julianday(dms.ended_at) - "
        "julianday(dms.started_at)) * 1440 < 30 THEN 'under_30m' WHEN "
        "(julianday(dms.ended_at) - julianday(dms.started_at)) * 1440 < 60 THEN '30_to_59m' "
        "WHEN (julianday(dms.ended_at) - julianday(dms.started_at)) * 1440 < 120 THEN "
        "'60_to_119m' ELSE '120_plus_m' END AS duration_band, COUNT(DISTINCT dms.id) AS "
        "sessions, COUNT(dmr.id) AS readings, COALESCE(SUM(dmr.power_kw_milli IS NOT NULL), "
        "0) AS readings_with_power, COUNT(DISTINCT dms.customer_id) AS customers, "
        "COUNT(DISTINCT dms.connector_id) AS connectors, COALESCE(MAX(dmr.power_kw_milli), "
        "0) AS max_power_kw_milli, COALESCE(MAX(dmr.meter_mwh) - MIN(dmr.meter_mwh), 0) AS "
        "meter_span_mwh FROM sessions dms LEFT JOIN meter_readings dmr ON dmr.session_id = "
        "dms.id WHERE dms.status = 'completed' AND dms.ended_at >= ? AND dms.ended_at < ? "
        "GROUP BY duration_band ORDER BY sessions DESC, duration_band",
        start,
        end,
        rows_key="bands",
        key="duration_band",
        labels=("under_30m", "30_to_59m", "60_to_119m", "120_plus_m"),
        ints=(
            "sessions",
            "readings",
            "readings_with_power",
            "customers",
            "connectors",
            "max_power_kw_milli",
            "meter_span_mwh",
        ),
        derived=(
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            SESSION_SHARE,
        ),
        totals=("sessions", "readings", "readings_with_power"),
    )


def connector_power_band_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by connector nameplate power band in a period.

    Delivered power only means something against the nameplate it came
    from. Readings grouped by connector power band show whether big
    plugs deliver big power or merely host small sessions at rapid
    prices.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cpc.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "cpc.max_power_kw < 50 THEN '22_to_49kw' WHEN cpc.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT cpc.id) AS "
        "connectors, COUNT(DISTINCT cps.id) AS sessions, COUNT(cpr.id) AS readings, "
        "COALESCE(SUM(cpr.power_kw_milli IS NOT NULL), 0) AS readings_with_power, "
        "COALESCE(MAX(cpr.power_kw_milli), 0) AS max_power_kw_milli, "
        "COALESCE(SUM(cpr.power_kw_milli), 0) AS power_kw_milli_total, COUNT(DISTINCT "
        "cps.customer_id) AS customers FROM connectors cpc LEFT JOIN sessions cps ON "
        "cps.connector_id = cpc.id AND cps.status = 'completed' AND cps.ended_at >= ? AND "
        "cps.ended_at < ? LEFT JOIN meter_readings cpr ON cpr.session_id = cps.id GROUP BY "
        "power_band ORDER BY connectors DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "connectors",
            "sessions",
            "readings",
            "readings_with_power",
            "max_power_kw_milli",
            "power_kw_milli_total",
            "customers",
        ),
        derived=(
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("average_power_kw_milli", "avg", "power_kw_milli_total", "readings_with_power"),
            SESSION_SHARE,
        ),
        totals=("connectors", "sessions", "readings"),
    )


def site_country_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site country in a period.

    Support cover, spares and grid rules differ by country, so a fault
    backlog pooled across borders hides the country that cannot clear
    it. Faults by site country, unknown country apart, keeps each
    queue visible.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(cts.country_code, 'unknown') AS country_code, "
        "COUNT(DISTINCT cts.id) AS sites, COUNT(DISTINCT ctp.id) AS charge_points, "
        "COUNT(ctf.id) AS faults, COALESCE(SUM(ctf.severity IN ('high', 'critical')), 0) AS "
        "severe, COALESCE(SUM(ctf.severity = 'critical'), 0) AS critical, "
        "COALESCE(SUM(ctf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(ctf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM sites cts LEFT JOIN charge_points ctp ON ctp.site_id = cts.id "
        "LEFT JOIN faults ctf ON ctf.charge_point_id = ctp.id AND ctf.reported_at >= ? AND "
        "ctf.reported_at < ? GROUP BY country_code ORDER BY sites DESC, country_code",
        start,
        end,
        rows_key="countries",
        strs=("country_code",),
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
        totals=("sites", "charge_points", "faults", "severe"),
    )


def charge_point_age_band_faults(conn: sqlite3.Connection, today: date) -> Record:
    """Faults by charge point age band as of a date as of a date.

    Old chargers fault for wear, new chargers fault for teething, and
    the fixes differ. Banding charge points by installed age from a
    stated date, unknown install dates apart, separates the two
    failure populations.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN agc.installed_on IS NULL THEN 'unknown' WHEN "
        "agc.installed_on >= date(?, '-1 year') THEN 'under_1y' WHEN agc.installed_on >= "
        "date(?, '-3 years') THEN '1_to_3y' ELSE 'over_3y' END AS age_band, COUNT(DISTINCT "
        "agc.id) AS charge_points, COUNT(DISTINCT agc.site_id) AS sites, COUNT(DISTINCT "
        "agc.vendor) AS vendors, COUNT(agf.id) AS faults, COALESCE(SUM(agf.severity IN "
        "('high', 'critical')), 0) AS severe, COALESCE(SUM(agf.status IN ('open', "
        "'acknowledged', 'in_progress')), 0) AS open_faults, COALESCE(SUM(agf.status IN "
        "('resolved', 'closed')), 0) AS resolved_faults FROM charge_points agc LEFT JOIN "
        "faults agf ON agf.charge_point_id = agc.id GROUP BY age_band ORDER BY "
        "charge_points DESC, age_band",
        (2 * (today.isoformat(),)),
        rows_key="bands",
        key="age_band",
        labels=("unknown", "under_1y", "1_to_3y", "over_3y"),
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
        totals=("charge_points", "faults", "severe", "open_faults"),
        today=today,
    )


def vehicle_battery_band_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by vehicle battery size band in a period.

    Big-battery cars should show longer, denser meter trails; when
    they do not, telemetry is dropping. Readings by battery band, no-
    vehicle sessions apart, shows where the trail thins against
    expectation.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN bms.vehicle_id IS NULL THEN 'no_vehicle' WHEN "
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
        start,
        end,
        rows_key="bands",
        key="battery_band",
        labels=("no_vehicle", "under_40kwh", "40_to_69kwh", "70_plus_kwh"),
        ints=(
            "sessions",
            "readings",
            "readings_with_power",
            "vehicles",
            "customers",
            "max_power_kw_milli",
            "meter_span_mwh",
        ),
        derived=(
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            SESSION_SHARE,
        ),
        totals=("sessions", "readings", "vehicles"),
    )


def site_grid_capacity_band_meter_readings(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Meter readings by site grid capacity band in a period.

    A small grid connection should still meter every session it
    hosts. Readings grouped by the capacity of the site behind the
    plug show whether thin telemetry follows thin connections or
    hides on the largest sites instead.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN gms.grid_capacity_kw < 200 THEN "
        "'under_200kw' WHEN gms.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN "
        "gms.grid_capacity_kw < 1000 THEN '500_to_999kw' ELSE '1000_plus_kw' END AS "
        "grid_band, COUNT(DISTINCT gms.id) AS sites, COUNT(DISTINCT gmp.id) AS "
        "charge_points, COUNT(DISTINCT gmc.id) AS connectors, COUNT(DISTINCT gmx.id) AS "
        "sessions, COUNT(gmr.id) AS readings, COALESCE(SUM(gmr.power_kw_milli IS NOT "
        "NULL), 0) AS readings_with_power, COALESCE(MAX(gmr.power_kw_milli), 0) AS "
        "max_power_kw_milli, COALESCE(MAX(gmr.meter_mwh) - MIN(gmr.meter_mwh), 0) AS "
        "meter_span_mwh FROM sites gms LEFT JOIN charge_points gmp ON gmp.site_id = "
        "gms.id LEFT JOIN connectors gmc ON gmc.charge_point_id = gmp.id LEFT JOIN "
        "sessions gmx ON gmx.connector_id = gmc.id AND gmx.status = 'completed' AND "
        "gmx.ended_at >= ? AND gmx.ended_at < ? LEFT JOIN meter_readings gmr ON "
        "gmr.session_id = gmx.id GROUP BY grid_band ORDER BY sites DESC, grid_band",
        start,
        end,
        rows_key="bands",
        key="grid_band",
        labels=GRID_BANDS,
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "readings",
            "readings_with_power",
            "max_power_kw_milli",
            "meter_span_mwh",
        ),
        derived=(
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
        ),
        totals=("sites", "sessions", "readings"),
    )


def charge_point_vendor_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by charge point vendor in a period.

    Firmware and metering hardware arrive with the vendor, so a
    telemetry gap that follows one make is a supplier conversation,
    not a site visit. Vendorless charge points stay apart rather
    than diluting a named make.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(vmp.vendor, 'unknown') AS vendor, "
        "COUNT(DISTINCT vmp.id) AS charge_points, COUNT(DISTINCT vmc.id) AS connectors, "
        "COUNT(DISTINCT vmx.id) AS sessions, COUNT(vmr.id) AS readings, "
        "COALESCE(SUM(vmr.power_kw_milli IS NOT NULL), 0) AS readings_with_power, "
        "COALESCE(SUM(vmr.power_kw_milli), 0) AS power_kw_milli_total, "
        "COALESCE(MAX(vmr.power_kw_milli), 0) AS max_power_kw_milli FROM charge_points "
        "vmp LEFT JOIN connectors vmc ON vmc.charge_point_id = vmp.id LEFT JOIN "
        "sessions vmx ON vmx.connector_id = vmc.id AND vmx.status = 'completed' AND "
        "vmx.ended_at >= ? AND vmx.ended_at < ? LEFT JOIN meter_readings vmr ON "
        "vmr.session_id = vmx.id GROUP BY vendor ORDER BY charge_points DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        ints=(
            "charge_points",
            "connectors",
            "sessions",
            "readings",
            "readings_with_power",
            "power_kw_milli_total",
            "max_power_kw_milli",
        ),
        derived=(
            ("average_power_kw_milli", "avg", "power_kw_milli_total", "readings_with_power"),
            ("reading_share_permille", "share", "readings", "readings"),
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
        ),
        totals=("charge_points", "sessions", "readings"),
        drop=("power_kw_milli_total",),
    )


def vehicle_max_charge_band_meter_readings(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Meter readings by vehicle maximum charge rate band in a period.

    Battery size says how much a car can take; its charge ceiling
    says how fast. Readings by that ceiling, no-vehicle and
    unrecorded ceilings apart, show whether fast cars really draw
    fast power or taper behind a rapid plug.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN xmx.vehicle_id IS NULL THEN "
        "'no_vehicle' WHEN xmv.max_charge_kw IS NULL THEN 'unknown_limit' WHEN "
        "xmv.max_charge_kw < 50 THEN 'under_50kw' WHEN xmv.max_charge_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS charge_band, COUNT(DISTINCT xmx.id) AS "
        "sessions, COUNT(xmr.id) AS readings, COALESCE(SUM(xmr.power_kw_milli IS NOT "
        "NULL), 0) AS readings_with_power, COUNT(DISTINCT xmx.vehicle_id) AS vehicles, "
        "COUNT(DISTINCT xmx.customer_id) AS customers, COALESCE(MAX(xmr.power_kw_milli), "
        "0) AS max_power_kw_milli, COALESCE(MAX(xmr.meter_mwh) - MIN(xmr.meter_mwh), 0) "
        "AS meter_span_mwh FROM sessions xmx LEFT JOIN vehicles xmv ON xmv.id = "
        "xmx.vehicle_id LEFT JOIN meter_readings xmr ON xmr.session_id = xmx.id WHERE "
        "xmx.status = 'completed' AND xmx.ended_at >= ? AND xmx.ended_at < ? GROUP BY "
        "charge_band ORDER BY sessions DESC, charge_band",
        start,
        end,
        rows_key="bands",
        key="charge_band",
        labels=("no_vehicle", "unknown_limit", "under_50kw", "50_to_149kw", "150_plus_kw"),
        ints=(
            "sessions",
            "readings",
            "readings_with_power",
            "vehicles",
            "customers",
            "max_power_kw_milli",
            "meter_span_mwh",
        ),
        derived=(
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            SESSION_SHARE,
        ),
        totals=("sessions", "readings", "vehicles"),
    )


def roaming_partner_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by roaming partner in a period.

    Partner sessions are settled on trust in the meter trail, so a
    partner whose drivers charge without samples is a settlement
    dispute waiting to happen. Readings per partner keep that trail
    auditable before the invoice argues about it.
    """
    return period_labels(
        conn,
        "SELECT rmp.code AS partner_code, COUNT(DISTINCT "
        "rmp.id) AS partners, COUNT(DISTINCT rmx.id) AS sessions, COUNT(rmr.id) AS "
        "readings, COALESCE(SUM(rmr.power_kw_milli IS NOT NULL), 0) AS "
        "readings_with_power, COUNT(DISTINCT rmx.connector_id) AS connectors, "
        "COALESCE(MAX(rmr.power_kw_milli), 0) AS max_power_kw_milli, "
        "COALESCE(MAX(rmr.meter_mwh) - MIN(rmr.meter_mwh), 0) AS meter_span_mwh FROM "
        "roaming_partners rmp LEFT JOIN sessions rmx ON rmx.roaming_partner_id = "
        "rmp.id AND rmx.status = 'completed' AND rmx.ended_at >= ? AND rmx.ended_at < "
        "? LEFT JOIN meter_readings rmr ON rmr.session_id = rmx.id GROUP BY "
        "partner_code ORDER BY partners DESC, partner_code",
        start,
        end,
        rows_key="partner_codes",
        strs=("partner_code",),
        ints=(
            "partners",
            "sessions",
            "readings",
            "readings_with_power",
            "connectors",
            "max_power_kw_milli",
            "meter_span_mwh",
        ),
        derived=(
            ("sessions_per_partner_milli", "avg_milli", "sessions", "partners"),
            ("readings_per_session_milli", "avg_milli", "readings", "sessions"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
        ),
        totals=("partners", "sessions", "readings"),
    )


def load_event_reason_meter_power(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter power recorded inside load event windows, by reason.

    A cap only bites if delivered power actually falls while it is
    in force. Samples timestamped inside each event window, grouped
    by why the cap was called, show which reasons move power and
    which merely annotate it.
    """
    return period_bands(
        conn,
        "SELECT lme.reason AS reason, COUNT(DISTINCT lme.id) AS "
        "events, COUNT(DISTINCT lme.site_id) AS sites, COUNT(DISTINCT CASE WHEN "
        "lmr.id IS NOT NULL THEN lmx.id END) AS sessions, COUNT(DISTINCT lmr.id) AS "
        "readings, COUNT(DISTINCT CASE WHEN lmr.power_kw_milli IS NOT NULL THEN lmr.id "
        "END) AS readings_with_power, COALESCE(MAX(lmr.power_kw_milli), 0) AS "
        "max_power_kw_milli, COALESCE(MIN(lmr.power_kw_milli), 0) AS "
        "min_power_kw_milli FROM load_events lme LEFT JOIN charge_points lmp ON "
        "lmp.site_id = lme.site_id LEFT JOIN connectors lmc ON lmc.charge_point_id = "
        "lmp.id LEFT JOIN sessions lmx ON lmx.connector_id = lmc.id LEFT JOIN "
        "meter_readings lmr ON lmr.session_id = lmx.id AND lmr.recorded_at >= "
        "lme.starts_at AND lmr.recorded_at < lme.ends_at WHERE lme.starts_at >= ? AND "
        "lme.starts_at < ? GROUP BY reason ORDER BY events DESC, reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=LOAD_REASONS,
        ints=(
            "events",
            "sites",
            "sessions",
            "readings",
            "readings_with_power",
            "max_power_kw_milli",
            "min_power_kw_milli",
        ),
        derived=(
            ("readings_per_event_milli", "avg_milli", "readings", "events"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            ("power_range_kw_milli", "diff", "max_power_kw_milli", "min_power_kw_milli"),
        ),
        totals=("events", "readings"),
    )


def customer_credit_band_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter readings by customer credit limit band in a period.

    Credit bands decide who may charge on account; the meter trail
    decides what they owe. Readings by credit band show whether the
    accounts carrying the most exposure also carry the thinnest
    evidence for their bills.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cms.credit_limit_cents = 0 THEN "
        "'zero' WHEN cms.credit_limit_cents < 5000 THEN 'under_50' WHEN "
        "cms.credit_limit_cents < 20000 THEN '50_to_199' ELSE '200_plus' END AS "
        "credit_band, COUNT(DISTINCT cms.id) AS customers, COUNT(DISTINCT cmx.id) AS "
        "sessions, COUNT(cmr.id) AS readings, COALESCE(SUM(cmr.power_kw_milli IS NOT "
        "NULL), 0) AS readings_with_power, COUNT(DISTINCT cmx.connector_id) AS "
        "connectors, COALESCE(MAX(cmr.power_kw_milli), 0) AS max_power_kw_milli FROM "
        "customers cms LEFT JOIN sessions cmx ON cmx.customer_id = cms.id AND "
        "cmx.status = 'completed' AND cmx.ended_at >= ? AND cmx.ended_at < ? LEFT JOIN "
        "meter_readings cmr ON cmr.session_id = cmx.id GROUP BY credit_band ORDER BY "
        "customers DESC, credit_band",
        start,
        end,
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=(
            "customers",
            "sessions",
            "readings",
            "readings_with_power",
            "connectors",
            "max_power_kw_milli",
        ),
        derived=(
            ("readings_per_customer_milli", "avg_milli", "readings", "customers"),
            ("powered_reading_permille", "permille", "readings_with_power", "readings"),
            SESSION_SHARE,
        ),
        totals=("customers", "sessions", "readings"),
    )
