"""Session quality read models: anomalies, meter readings, idle fees."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, validate_limit
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def _count_flags(counts: dict[str, int], flags: list[str]) -> None:
    for flag in flags:
        counts[flag] = counts.get(flag, 0) + 1


def anomaly_scan(conn: sqlite3.Connection, scan_start: date,
                 scan_end: date, limit: int = 20) -> Record:
    """Stored sessions that break physical or pricing invariants.

    The domain refuses most of these at write time, so a hit means a
    row arrived around the domain or an older rule let it through.
    Sessions are selected by start date in the period.
    """
    validate_limit(limit, maximum=175)
    bounds = period_bounds(scan_start, scan_end)
    rows = conn.execute(
        "SELECT id AS session_id, connector_id, customer_id, status,"
        " started_at, ended_at, start_meter_mwh, end_meter_mwh,"
        " energy_mwh, amount_cents, tax_cents, idle_minutes"
        " FROM sessions WHERE started_at >= ? AND started_at < ?"
        " ORDER BY started_at, id", bounds).fetchall()
    anomaly_flag_counts: dict[str, int] = {}
    anomalies: list[Record] = []
    for row in rows:
        anomaly_flags: list[str] = []
        started = parse_ts(str(row["started_at"]))
        ended = parse_ts(str(row["ended_at"])) if row["ended_at"] else None
        duration_minutes = (int((ended - started).total_seconds() // 60)
                            if ended else None)
        if row["status"] == "completed" and not row["energy_mwh"]:
            anomaly_flags.append("zero_energy_completed")
        if row["energy_mwh"] and not row["amount_cents"]:
            anomaly_flags.append("zero_amount_with_energy")
        if int(row["tax_cents"]) > int(row["amount_cents"]):
            anomaly_flags.append("tax_exceeds_amount")
        if row["status"] == "completed" and ended is None:
            anomaly_flags.append("missing_end_completed")
        if ended is not None and ended < started:
            anomaly_flags.append("ended_before_started")
        if (row["end_meter_mwh"] is not None
                and int(row["end_meter_mwh"]) < int(row["start_meter_mwh"])):
            anomaly_flags.append("meter_backwards")
        if duration_minutes is not None and duration_minutes > 24 * 60:
            anomaly_flags.append("duration_over_24h")
        if (duration_minutes is not None
                and int(row["idle_minutes"]) > duration_minutes):
            anomaly_flags.append("idle_exceeds_duration")
        if not anomaly_flags:
            continue  # clean session, nothing to report
        _count_flags(anomaly_flag_counts, anomaly_flags)
        anomalies.append({
            "session_id": row["session_id"], "status": row["status"],
            "connector_id": row["connector_id"], "customer_id": row["customer_id"],
            "started_at": row["started_at"], "ended_at": row["ended_at"],
            "duration_minutes": duration_minutes,
            "energy_mwh": row["energy_mwh"],
            "amount_cents": row["amount_cents"],
            "tax_cents": row["tax_cents"],
            "idle_minutes": row["idle_minutes"], "flags": anomaly_flags})
    return {
        "period": period_pair(scan_start, scan_end),
        "sessions_scanned": len(rows), "anomaly_sessions": len(anomalies),
        "flag_counts": anomaly_flag_counts, "anomalies": anomalies[:limit],
        "limit": limit, "truncated": len(anomalies) > limit,
    }


def meter_reading_quality(conn: sqlite3.Connection, quality_start: date,
                          quality_end: date, limit: int = 20) -> Record:
    """Reading-series defects for sessions starting in the period.

    Flags backwards meters, gaps over an hour, duplicate timestamps,
    readings outside the session window and missing power samples.
    The domain refuses backwards readings live, so those hits are
    rows written around it.
    """
    validate_limit(limit, maximum=125)
    meter_bounds = period_bounds(quality_start, quality_end)
    session_rows = conn.execute(
        "SELECT id AS session_id, status, started_at, ended_at,"
        " start_meter_mwh, end_meter_mwh FROM sessions"
        " WHERE started_at >= ? AND started_at < ? ORDER BY id",
        meter_bounds).fetchall()
    reading_rows = conn.execute(
        "SELECT reading.id AS reading_id, reading.session_id AS session_id,"
        " reading.recorded_at AS recorded_at,"
        " reading.meter_mwh AS meter_mwh,"
        " reading.power_kw_milli AS power_kw_milli"
        " FROM meter_readings reading JOIN sessions charging"
        " ON charging.id = reading.session_id"
        " WHERE charging.started_at >= ? AND charging.started_at < ?"
        " ORDER BY reading.session_id, reading.recorded_at, reading.id",
        tuple(meter_bounds)).fetchall()
    readings_by_session: dict[int, list[Record]] = {}
    for reading in reading_rows:
        readings_by_session.setdefault(int(reading["session_id"]), []).append(
            dict(reading))
    meter_flag_counts: dict[str, int] = {}
    session_reports: list[Record] = []
    total_gaps = 0
    for session in session_rows:
        readings = readings_by_session.get(int(session["session_id"]), [])
        reading_flags: list[str] = []
        started = parse_ts(str(session["started_at"]))
        ended = (parse_ts(str(session["ended_at"]))
                 if session["ended_at"] else None)
        seen_stamps: set[str] = set()
        previous_meter: int | None = None
        previous_stamp = None
        gap_count = 0
        for reading in readings:
            stamp = parse_ts(str(reading["recorded_at"]))
            meter = as_int(reading, "meter_mwh")
            if previous_meter is not None and meter < previous_meter:
                reading_flags.append("backwards_reading")
            if previous_stamp is not None:
                gap_minutes = int((stamp - previous_stamp).total_seconds() // 60)
                if gap_minutes > 60:
                    gap_count += 1
            if str(reading["recorded_at"]) in seen_stamps:
                reading_flags.append("duplicate_timestamp")
            seen_stamps.add(str(reading["recorded_at"]))
            if stamp < started or (ended is not None and stamp > ended):
                reading_flags.append("outside_session_window")
            if reading["power_kw_milli"] is None:
                reading_flags.append("missing_power")
            previous_meter = meter
            previous_stamp = stamp
        if gap_count:
            reading_flags.append("gap_over_60m")
        total_gaps += gap_count
        unique_flags = sorted(set(reading_flags))
        _count_flags(meter_flag_counts, unique_flags)
        session_reports.append({
            "session_id": session["session_id"], "status": session["status"],
            "readings": len(readings), "gaps_over_60m": gap_count,
            "missing_power": sum(1 for reading in readings
                                 if reading["power_kw_milli"] is None),
            "first_reading_at": readings[0]["recorded_at"] if readings else None,
            "last_reading_at": readings[-1]["recorded_at"] if readings else None,
            "flags": unique_flags})
    defective = [report for report in session_reports if report["flags"]]
    defective.sort(key=lambda report: (-len(report["flags"]),  # type: ignore[arg-type]
                                       as_int(report, "session_id")))
    return {
        "period": period_pair(quality_start, quality_end),
        "sessions": len(session_rows), "readings": len(reading_rows),
        "sessions_with_readings": sum(1 for report in session_reports
                                      if as_int(report, "readings")),
        "sessions_without_readings": sum(1 for report in session_reports
                                         if not as_int(report, "readings")),
        "defective_sessions": len(defective), "gaps_over_60m": total_gaps,
        "missing_power_readings": sum(as_int(report, "missing_power")
                                      for report in session_reports),
        "flag_counts": meter_flag_counts, "worst_sessions": defective[:limit],
        "limit": limit, "truncated": len(defective) > limit,
    }


def idle_fee_audit(conn: sqlite3.Connection, audit_start: date,
                   audit_end: date) -> Record:
    """Expected idle fees for completed sessions, by tariff.

    Idle cents are not stored separately, so they are recomputed
    from stored idle minutes and the tariff's current fee/grace:
    billable minutes are idle minus grace, floored at zero per
    session, exactly as pricing computes them.
    """
    bounds = period_bounds(audit_start, audit_end)
    rows = conn.execute(
        "SELECT idle_session.id AS session_id, idle_session.idle_minutes AS idle_minutes,"
        " idle_session.amount_cents AS amount_cents,"
        " idle_tariff.id AS tariff_id, idle_tariff.name AS tariff_name,"
        " idle_tariff.currency AS currency,"
        " idle_tariff.idle_fee_cents_per_min AS fee_per_min,"
        " idle_tariff.idle_grace_min AS grace_min"
        " FROM sessions idle_session JOIN tariffs idle_tariff"
        " ON idle_tariff.id = idle_session.tariff_id"
        " WHERE idle_session.status = 'completed' AND idle_session.ended_at >= ?"
        " AND idle_session.ended_at < ? ORDER BY idle_session.id", bounds).fetchall()
    tariffs: dict[int, Record] = {}
    top_sessions: list[Record] = []
    for row in rows:
        idle = int(row["idle_minutes"])
        billable = max(0, idle - int(row["grace_min"]))
        expected = billable * int(row["fee_per_min"])
        entry = tariffs.setdefault(int(row["tariff_id"]), {
            "tariff_id": row["tariff_id"], "tariff_name": row["tariff_name"],
            "currency": row["currency"], "sessions": 0,
            "sessions_with_idle": 0, "idle_minutes": 0,
            "billable_minutes": 0, "expected_idle_cents": 0,
            "fee_per_min": row["fee_per_min"], "grace_min": row["grace_min"]})
        entry["sessions"] = as_int(entry, "sessions") + 1
        entry["sessions_with_idle"] = (as_int(entry, "sessions_with_idle")
                                       + (1 if idle else 0))
        entry["idle_minutes"] = as_int(entry, "idle_minutes") + idle
        entry["billable_minutes"] = as_int(entry, "billable_minutes") + billable
        entry["expected_idle_cents"] = (as_int(entry, "expected_idle_cents")
                                        + expected)
        if idle:
            top_sessions.append({
                "session_id": row["session_id"], "tariff_id": row["tariff_id"],
                "idle_minutes": idle, "billable_minutes": billable,
                "expected_idle_cents": expected, "amount_cents": row["amount_cents"]})
    top_sessions = sorted(
        top_sessions,
        key=lambda entry: (-as_int(entry, "expected_idle_cents"),
                           -as_int(entry, "idle_minutes"),
                           as_int(entry, "session_id")))
    ordered = [tariffs[key] for key in sorted(tariffs)]
    idle_totals = dict.fromkeys(
        ("sessions_with_idle", "idle_minutes", "billable_minutes",
         "expected_idle_cents"), 0)
    for tariff_entry in ordered:
        for idle_field in idle_totals:
            idle_totals[idle_field] += as_int(tariff_entry, idle_field)
    return {
        "period": period_pair(audit_start, audit_end),
        "sessions": len(rows), **idle_totals,
        "by_tariff": ordered, "top_sessions": top_sessions[:10],
        "basis": "current tariff fee/grace applied to stored idle minutes",
    }
