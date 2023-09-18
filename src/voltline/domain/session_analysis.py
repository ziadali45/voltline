"""Session analysis: demand shape, size bands, concentration, yield.

Deeper period read models over completed sessions; every report is a
grouped query (or two) with exact integer shares, never a row loop
issuing queries. Sessions are selected by start time in the period.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def hourly_profile(conn: sqlite3.Connection, profile_start: date,
                   profile_end: date) -> Record:
    """Completed charging by start hour, all 24 hours always present.

    Empty hours read as explicit zeros so a demand curve never has
    holes; the peak hour is the earliest hour at maximum energy.
    """
    hour_bounds = period_bounds(profile_start, profile_end)
    grouped = {int(row["start_hour"]): dict(row) for row in conn.execute(
        "SELECT CAST(strftime('%H', started_at) AS INTEGER) AS start_hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes"
        " FROM sessions WHERE status = 'completed'"
        " AND started_at >= ? AND started_at < ? GROUP BY start_hour",
        hour_bounds).fetchall()}
    total_energy = sum(as_int(row, "energy_mwh") for row in grouped.values())
    hours: list[Record] = []
    for hour in range(24):
        bucket = grouped.get(hour, {"sessions": 0, "energy_mwh": 0,
                                    "revenue_cents": 0, "idle_minutes": 0})
        hours.append({
            "hour": hour, "sessions": as_int(bucket, "sessions"),
            "energy_mwh": as_int(bucket, "energy_mwh"),
            "revenue_cents": as_int(bucket, "revenue_cents"),
            "idle_minutes": as_int(bucket, "idle_minutes"),
            "energy_share_permille": permille_of(
                as_int(bucket, "energy_mwh"), total_energy)})
    peak = max(hours, key=lambda row: (as_int(row, "energy_mwh"),
                                       -as_int(row, "hour")))
    return {
        "period": period_pair(profile_start, profile_end), "hours": hours,
        "sessions": sum(as_int(row, "sessions") for row in hours),
        "energy_mwh": total_energy,
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in hours),
        "peak_hour": as_int(peak, "hour") if total_energy else None,
        "peak_energy_mwh": as_int(peak, "energy_mwh"),
    }
