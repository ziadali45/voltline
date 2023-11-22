"""Meter analysis: reading power, coverage, cadence and reach.

Read models over meter readings joined to their sessions. Power is
stored in milli-kW and averaged in that unit; missing power is
counted beside every average. Meter span is max minus min reading
for a session, compared with stored session energy rather than
assumed to agree with it.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def power_bands(conn: sqlite3.Connection, meter_power_start: date,
                meter_power_end: date) -> Record:
    """Meter readings by instantaneous power band in a period.

    Bands are unknown, under 7 kW, 7-21, 22-49 and 50-plus. Unknown
    power is a band of its own: a reading without power still proves
    the meter was alive, but says nothing about charging rate.
    """
    meter_power_window = period_bounds(meter_power_start, meter_power_end)
    power_source = conn.execute(
        "SELECT CASE WHEN mp.power_kw_milli IS NULL THEN 'unknown'"
        " WHEN mp.power_kw_milli < 7000 THEN 'under_7kw'"
        " WHEN mp.power_kw_milli < 22000 THEN '7_to_21kw'"
        " WHEN mp.power_kw_milli < 50000 THEN '22_to_49kw'"
        " ELSE '50_plus_kw' END AS power_band,"
        " COUNT(*) AS readings, COUNT(DISTINCT mp.session_id) AS sessions,"
        " COUNT(DISTINCT ms.customer_id) AS customers,"
        " COUNT(DISTINCT ms.connector_id) AS connectors,"
        " COALESCE(SUM(mp.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(SUM(mp.power_kw_milli), 0) AS power_total_milli_kw,"
        " COALESCE(MAX(mp.power_kw_milli), 0) AS peak_power_milli_kw,"
        " MIN(mp.recorded_at) AS first_recorded_at,"
        " MAX(mp.recorded_at) AS last_recorded_at"
        " FROM meter_readings mp JOIN sessions ms ON ms.id = mp.session_id"
        " WHERE mp.recorded_at >= ? AND mp.recorded_at < ?"
        " GROUP BY power_band", meter_power_window).fetchall()
    power_found = {str(r["power_band"]): r for r in power_source}
    total_power_readings = sum(int(r["readings"]) for r in power_source)
    meter_power_rows: list[Record] = []
    for power_label in ("unknown", "under_7kw", "7_to_21kw", "22_to_49kw", "50_plus_kw"):
        power_row = power_found.get(power_label)
        if power_row is None:
            meter_power_rows.append({
                "power_band": power_label, "readings": 0, "sessions": 0,
                "customers": 0, "connectors": 0, "power_known": 0,
                "power_total_milli_kw": 0, "peak_power_milli_kw": 0,
                "first_recorded_at": None, "last_recorded_at": None,
                "average_power_milli_kw": 0, "share_permille": 0})
        else:
            power_entry = typed_row(
                power_row, ints=("readings", "sessions", "customers", "connectors",
                                 "power_known", "power_total_milli_kw",
                                 "peak_power_milli_kw"), strs=("power_band",))
            power_entry["first_recorded_at"] = power_row["first_recorded_at"]
            power_entry["last_recorded_at"] = power_row["last_recorded_at"]
            power_known = as_int(power_entry, "power_known")
            power_entry["average_power_milli_kw"] = (
                round_ratio(as_int(power_entry, "power_total_milli_kw"), power_known)
                if power_known else 0)
            power_entry["share_permille"] = permille_of(
                as_int(power_entry, "readings"), total_power_readings)
            meter_power_rows.append(power_entry)
    return {
        "period": period_pair(meter_power_start, meter_power_end), "bands": meter_power_rows,
        "readings": total_power_readings,
        "power_known": sum(as_int(r, "power_known") for r in meter_power_rows),
        "peak_power_milli_kw": max((as_int(r, "peak_power_milli_kw")
                                    for r in meter_power_rows), default=0),
        "unknown_power_readings": as_int(meter_power_rows[0], "readings"),
    }


def session_coverage(conn: sqlite3.Connection, coverage_start: date,
                     coverage_end: date, *, limit: int = 20) -> Record:
    """Meter coverage per completed session, missing readings first.

    Coverage is missing at zero readings, sparse at one or two and
    covered at three or more. Meter span is compared with stored
    energy: a covered session whose span disagrees with its billed
    energy is a reconciliation problem, not a metering success.
    """
    common.validate_limit(limit, maximum=401)
    session_coverage_window = period_bounds(coverage_start, coverage_end)
    session_coverage_source = conn.execute(
        "SELECT mcs.id AS session_id, mcc.label AS connector_label,"
        " mcc.standard AS standard, mst.code AS site_code,"
        " mcu.name AS customer_name, mcs.started_at AS started_at,"
        " mcs.ended_at AS ended_at, mcs.energy_mwh AS energy_mwh,"
        " mcs.amount_cents AS amount_cents, COUNT(mcm.id) AS readings,"
        " MIN(mcm.recorded_at) AS first_recorded_at,"
        " MAX(mcm.recorded_at) AS last_recorded_at,"
        " MIN(mcm.meter_mwh) AS meter_min_mwh, MAX(mcm.meter_mwh) AS meter_max_mwh,"
        " COALESCE(SUM(mcm.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(MAX(mcm.power_kw_milli), 0) AS peak_power_milli_kw,"
        " CAST(ROUND((julianday(mcs.ended_at) - julianday(mcs.started_at)) * 1440)"
        " AS INTEGER) AS duration_minutes"
        " FROM sessions mcs"
        " JOIN connectors mcc ON mcc.id = mcs.connector_id"
        " JOIN charge_points mcp ON mcp.id = mcc.charge_point_id"
        " JOIN sites mst ON mst.id = mcp.site_id"
        " LEFT JOIN customers mcu ON mcu.id = mcs.customer_id"
        " LEFT JOIN meter_readings mcm ON mcm.session_id = mcs.id"
        " WHERE mcs.status = 'completed' AND mcs.started_at >= ?"
        " AND mcs.started_at < ?"
        " GROUP BY mcs.id, mcc.label, mcc.standard, mst.code, mcu.name,"
        " mcs.started_at, mcs.ended_at, mcs.energy_mwh, mcs.amount_cents"
        " ORDER BY readings ASC, mcs.started_at, mcs.id", session_coverage_window).fetchall()
    session_session_coverage_rows: list[Record] = []
    for session_coverage_row in session_coverage_source[:limit]:
        session_coverage_entry = typed_row(
            session_coverage_row, ints=("session_id", "energy_mwh", "amount_cents", "readings",
                                "power_known", "peak_power_milli_kw",
                                "duration_minutes"),
            strs=("connector_label", "standard", "site_code"))
        session_coverage_entry["customer_name"] = session_coverage_row["customer_name"]
        session_coverage_entry["started_at"] = session_coverage_row["started_at"]
        session_coverage_entry["ended_at"] = session_coverage_row["ended_at"]
        session_coverage_entry["first_recorded_at"] = session_coverage_row["first_recorded_at"]
        session_coverage_entry["last_recorded_at"] = session_coverage_row["last_recorded_at"]
        reading_count = as_int(session_coverage_entry, "readings")
        meter_span = (int(session_coverage_row["meter_max_mwh"])
                      - int(session_coverage_row["meter_min_mwh"])) if reading_count else 0
        session_coverage_entry["meter_span_mwh"] = meter_span
        session_coverage_entry["span_minus_energy_mwh"] = (
            meter_span - as_int(session_coverage_entry, "energy_mwh"))
        duration = as_int(session_coverage_entry, "duration_minutes")
        session_coverage_entry["readings_per_hour_milli"] = (
            average_milli(reading_count * 60, duration) if duration else 0)
        session_coverage_entry["coverage_status"] = (
            "missing" if reading_count == 0
            else "sparse" if reading_count < 3 else "covered")
        session_session_coverage_rows.append(session_coverage_entry)
    return {
        "period": period_pair(coverage_start, coverage_end),
        "sessions": session_session_coverage_rows, "session_total": len(session_coverage_source),
        "truncated": len(session_coverage_source) > limit, "limit": limit,
        "readings": sum(as_int(r, "readings") for r in session_session_coverage_rows),
        "missing_sessions": sum(1 for r in session_session_coverage_rows
                                if r["coverage_status"] == "missing"),
        "sparse_sessions": sum(1 for r in session_session_coverage_rows
                               if r["coverage_status"] == "sparse"),
        "covered_sessions": sum(1 for r in session_session_coverage_rows
                                if r["coverage_status"] == "covered"),
    }


def connector_metering(conn: sqlite3.Connection, metering_start: date,
                       metering_end: date, *, limit: int = 20) -> Record:
    """Metering volume and span per connector, idle plugs included.

    Span is summed from per-session max-minus-min readings, never
    from the connector's global min and max, which would invent
    energy between unrelated sessions. Average power divides by
    readings that actually carry power.
    """
    common.validate_limit(limit, maximum=409)
    metering_window = period_bounds(metering_start, metering_end)
    metering_source = conn.execute(
        "WITH session_span AS ("
        " SELECT gms.connector_id AS span_connector_id, gms.id AS span_session_id,"
        " gms.customer_id AS span_customer_id, COUNT(gmr.id) AS span_readings,"
        " MAX(gmr.meter_mwh) - MIN(gmr.meter_mwh) AS span_mwh,"
        " COALESCE(SUM(gmr.power_kw_milli), 0) AS span_power_total,"
        " COALESCE(SUM(gmr.power_kw_milli IS NOT NULL), 0) AS span_power_known,"
        " COALESCE(MAX(gmr.power_kw_milli), 0) AS span_peak_power"
        " FROM sessions gms JOIN meter_readings gmr ON gmr.session_id = gms.id"
        " WHERE gmr.recorded_at >= ? AND gmr.recorded_at < ?"
        " GROUP BY gms.connector_id, gms.id, gms.customer_id)"
        " SELECT gmc.id AS connector_id, gmc.label AS label, gmc.standard AS standard,"
        " gmc.status AS plug_status, gcp.serial AS charge_point_serial,"
        " gst.code AS site_code, COUNT(gss.span_session_id) AS sessions,"
        " COUNT(DISTINCT gss.span_customer_id) AS customers,"
        " COALESCE(SUM(gss.span_readings), 0) AS readings,"
        " COALESCE(SUM(gss.span_mwh), 0) AS meter_span_mwh,"
        " COALESCE(SUM(gss.span_power_total), 0) AS power_total_milli_kw,"
        " COALESCE(SUM(gss.span_power_known), 0) AS power_known,"
        " COALESCE(MAX(gss.span_peak_power), 0) AS peak_power_milli_kw"
        " FROM connectors gmc"
        " JOIN charge_points gcp ON gcp.id = gmc.charge_point_id"
        " JOIN sites gst ON gst.id = gcp.site_id"
        " LEFT JOIN session_span gss ON gss.span_connector_id = gmc.id"
        " GROUP BY gmc.id, gmc.label, gmc.standard, gmc.status, gcp.serial, gst.code"
        " ORDER BY readings DESC, gmc.id", metering_window).fetchall()
    metering_rows: list[Record] = []
    for metering_row in metering_source[:limit]:
        metering_entry = typed_row(
            metering_row, ints=("connector_id", "sessions", "customers", "readings",
                                "meter_span_mwh", "power_total_milli_kw", "power_known",
                                "peak_power_milli_kw"),
            strs=("site_code", "charge_point_serial", "plug_status", "standard", "label"))
        metering_sessions = as_int(metering_entry, "sessions")
        metering_readings = as_int(metering_entry, "readings")
        metering_span = as_int(metering_entry, "meter_span_mwh")
        metering_entry["readings_per_session_milli"] = (
            average_milli(metering_readings, metering_sessions) if metering_sessions else 0)
        metering_entry["span_per_session_milli_mwh"] = (
            average_milli(metering_span, metering_sessions) if metering_sessions else 0)
        metering_power_known = as_int(metering_entry, "power_known")
        metering_entry["average_power_milli_kw"] = (
            round_ratio(as_int(metering_entry, "power_total_milli_kw"),
                        metering_power_known) if metering_power_known else 0)
        metering_entry["power_known_permille"] = permille_of(
            metering_power_known, as_int(metering_entry, "readings"))
        metering_rows.append(metering_entry)
    return {
        "period": period_pair(metering_start, metering_end),
        "connectors": metering_rows, "connector_total": len(metering_source),
        "truncated": len(metering_source) > limit, "limit": limit,
        **common.totals_of(metering_rows, ("readings", "meter_span_mwh")),
        "unmetered_connectors": sum(1 for r in metering_rows
                                    if as_int(r, "readings") == 0),
    }


def hourly_profile(conn: sqlite3.Connection, hourly_start: date,
                   hourly_end: date) -> Record:
    """Meter readings by recorded hour, empty hours included.

    This is when meters reported, not when sessions started: a
    peak here with no matching session peak means readings are
    batched or delayed. Average power uses known-power readings.
    """
    hourly_window = period_bounds(hourly_start, hourly_end)
    hourly_source = conn.execute(
        "SELECT CAST(substr(hr.recorded_at, 12, 2) AS INTEGER) AS recorded_hour,"
        " COUNT(*) AS readings, COUNT(DISTINCT hr.session_id) AS sessions,"
        " COUNT(DISTINCT hs.customer_id) AS customers,"
        " COUNT(DISTINCT hs.connector_id) AS connectors,"
        " COALESCE(SUM(hr.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(SUM(hr.power_kw_milli), 0) AS power_total_milli_kw,"
        " COALESCE(MAX(hr.power_kw_milli), 0) AS peak_power_milli_kw"
        " FROM meter_readings hr JOIN sessions hs ON hs.id = hr.session_id"
        " WHERE hr.recorded_at >= ? AND hr.recorded_at < ?"
        " GROUP BY recorded_hour ORDER BY recorded_hour", hourly_window).fetchall()
    hourly_found = {int(r["recorded_hour"]): r for r in hourly_source}
    total_hourly_readings = sum(int(r["readings"]) for r in hourly_source)
    hourly_rows: list[Record] = []
    for hour_label in range(24):
        hourly_row = hourly_found.get(hour_label)
        if hourly_row is None:
            hourly_rows.append({
                "recorded_hour": hour_label, "readings": 0, "sessions": 0, "customers": 0,
                "connectors": 0, "power_known": 0, "power_total_milli_kw": 0,
                "peak_power_milli_kw": 0, "average_power_milli_kw": 0, "share_permille": 0})
        else:
            hourly_entry = typed_row(
                hourly_row, ints=("recorded_hour", "readings", "sessions", "customers",
                                  "connectors", "power_known", "power_total_milli_kw",
                                  "peak_power_milli_kw"))
            hourly_known = as_int(hourly_entry, "power_known")
            hourly_entry["average_power_milli_kw"] = (
                round_ratio(as_int(hourly_entry, "power_total_milli_kw"), hourly_known)
                if hourly_known else 0)
            hourly_entry["share_permille"] = permille_of(
                as_int(hourly_entry, "readings"), total_hourly_readings)
            hourly_rows.append(hourly_entry)
    busiest_hour = max(hourly_rows, key=lambda item: as_int(item, "readings"))
    hourly_peak = max((as_int(item, "peak_power_milli_kw") for item in hourly_rows),
                      default=0)
    return {
        "period": period_pair(hourly_start, hourly_end), "hours": hourly_rows,
        "readings": total_hourly_readings,
        "power_known": sum(as_int(r, "power_known") for r in hourly_rows),
        "peak_power_milli_kw": hourly_peak,
        "busiest_hour": as_int(busiest_hour, "recorded_hour"),
        "busiest_hour_readings": as_int(busiest_hour, "readings"),
        "active_hours": sum(1 for r in hourly_rows if as_int(r, "readings") > 0),
    }


def reading_cadence(conn: sqlite3.Connection, cadence_start: date,
                    cadence_end: date) -> Record:
    """Gaps between consecutive readings within each session.

    Gaps are computed with a lag window per session, so the idle
    time between two sessions is never counted as a metering gap.
    Buckets are up to 5, 6-15, 16-30, 31-60 and over 60 minutes.
    """
    reading_window = period_bounds(cadence_start, cadence_end)
    reading_source = conn.execute(
        "WITH ordered_readings AS ("
        " SELECT session_id AS gap_session_id, recorded_at AS gap_recorded_at,"
        " LAG(recorded_at) OVER (PARTITION BY session_id"
        " ORDER BY recorded_at, id) AS previous_recorded_at"
        " FROM meter_readings),"
        " gaps AS ("
        " SELECT gap_session_id,"
        " CAST(ROUND((julianday(gap_recorded_at)"
        " - julianday(previous_recorded_at)) * 1440) AS INTEGER) AS gap_minutes"
        " FROM ordered_readings WHERE previous_recorded_at IS NOT NULL"
        " AND gap_recorded_at >= ? AND gap_recorded_at < ?)"
        " SELECT CASE WHEN gap_minutes <= 5 THEN 'up_to_5'"
        " WHEN gap_minutes <= 15 THEN '6_to_15'"
        " WHEN gap_minutes <= 30 THEN '16_to_30'"
        " WHEN gap_minutes <= 60 THEN '31_to_60'"
        " ELSE 'over_60' END AS cadence_bucket,"
        " COUNT(*) AS gaps, COUNT(DISTINCT gap_session_id) AS sessions,"
        " COALESCE(SUM(gap_minutes), 0) AS total_gap_minutes,"
        " COALESCE(MAX(gap_minutes), 0) AS max_gap_minutes,"
        " COALESCE(MIN(gap_minutes), 0) AS min_gap_minutes"
        " FROM gaps GROUP BY cadence_bucket", reading_window).fetchall()
    cadence_found = {str(r["cadence_bucket"]): r for r in reading_source}
    total_cadence_gaps = sum(int(r["gaps"]) for r in reading_source)
    reading_rows: list[Record] = []
    for cadence_label in ("up_to_5", "6_to_15", "16_to_30", "31_to_60", "over_60"):
        reading_row = cadence_found.get(cadence_label)
        if reading_row is None:
            reading_rows.append({
                "cadence_bucket": cadence_label, "gaps": 0, "sessions": 0,
                "total_gap_minutes": 0, "max_gap_minutes": 0, "min_gap_minutes": 0,
                "average_gap_milli_minutes": 0, "share_permille": 0})
        else:
            reading_entry = typed_row(
                reading_row, ints=("gaps", "sessions", "total_gap_minutes",
                                   "max_gap_minutes", "min_gap_minutes"),
                strs=("cadence_bucket",))
            cadence_gaps = as_int(reading_entry, "gaps")
            reading_entry["average_gap_milli_minutes"] = average_milli(
                as_int(reading_entry, "total_gap_minutes"), cadence_gaps)
            reading_entry["share_permille"] = permille_of(
                cadence_gaps, total_cadence_gaps)
            reading_rows.append(reading_entry)
    return {
        "period": period_pair(cadence_start, cadence_end), "buckets": reading_rows,
        "gaps": total_cadence_gaps,
        "total_gap_minutes": sum(as_int(r, "total_gap_minutes") for r in reading_rows),
        "max_gap_minutes": max((as_int(r, "max_gap_minutes")
                                for r in reading_rows), default=0),
        "sessions_with_gaps": sum(as_int(r, "sessions") for r in reading_rows),
        "over_60_gaps": as_int(reading_rows[-1], "gaps"),
    }
