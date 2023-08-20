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
