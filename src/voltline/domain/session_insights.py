"""Session read models: meter series, reconciliation, stuck sweeps.

These answer operator questions over session and meter-reading rows
without owning new state, except ``sweep_stuck_sessions`` which faults
sessions that have plainly been abandoned. Aggregates are grouped SQL
or a single ordered scan of one session's readings, never a query per
row; money and energy stay integer cents/mWh throughout.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.charging import fault_session
from voltline.domain.common import load
from voltline.domain.pricing import quote
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, now_utc, parse_ts, period_bounds


def meter_series(
    conn: sqlite3.Connection, session_id: int, *, gap_minutes: int = 30
) -> Record:
    """One session's meter readings summarised, with telemetry gaps.

    A gap is an interval between consecutive readings longer than
    ``gap_minutes``: the energy still arrived (the meter is cumulative)
    but power telemetry was missing, which matters when a driver
    disputes the delivered energy. Average power is exact integer
    milli-kW over the first-to-last reading window.
    """
    if gap_minutes < 1:
        raise ValidationError("gap minutes must be positive", code="bad_gap")
    session = load(conn, "session", session_id)
    rows = conn.execute(
        "SELECT recorded_at, meter_mwh, power_kw_milli FROM meter_readings"
        " WHERE session_id = ? ORDER BY recorded_at, id",
        (session_id,),
    ).fetchall()
    gaps: list[Record] = []
    peak_power: int | None = None
    previous: datetime | None = None
    for row in rows:
        moment = parse_ts(str(row["recorded_at"]))
        if previous is not None:
            minutes = int((moment - previous).total_seconds()) // 60
            if minutes > gap_minutes:
                gaps.append({"from": format_ts(previous), "to": format_ts(moment),
                             "minutes": minutes})
        previous = moment
        if row["power_kw_milli"] is not None:
            peak_power = max(peak_power or 0, int(row["power_kw_milli"]))
    energy = int(rows[-1]["meter_mwh"]) - int(rows[0]["meter_mwh"]) if rows else 0
    span = 0
    if len(rows) > 1:
        first = parse_ts(str(rows[0]["recorded_at"]))
        last = parse_ts(str(rows[-1]["recorded_at"]))
        span = int((last - first).total_seconds()) // 60
    return {
        "session_id": session_id, "status": session["status"],
        "readings": len(rows), "energy_mwh": energy, "span_minutes": span,
        "peak_power_kw_milli": peak_power,
        "avg_power_kw_milli": round_ratio(energy * 60, span * 1000) if span else 0,
        "gaps": gaps, "gap_count": len(gaps),
    }
