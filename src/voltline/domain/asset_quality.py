"""Asset quality: standard utilisation, replacement scoring, capacity."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, period_pair, validate_limit
from voltline.domain.network_quality import age_days_on
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import UTC, format_ts, parse_ts, period_bounds


def utilisation_by_standard(conn: sqlite3.Connection, util_start: date,
                            util_end: date) -> Record:
    """Completed charging split by connector standard.

    Utilisation is plugged duration over connector-minutes available
    in the period (every plug of that standard, whole period), so a
    standard with many idle plugs reads low even with busy sessions.
    Average power is energy over plugged duration.
    """
    bounds = period_bounds(util_start, util_end)
    period_minutes = (util_end - util_start).days * 1440 + 1440
    util_rows = conn.execute(
        "SELECT plug.standard AS standard, plug.id AS connector_id,"
        " charging.id AS session_id, charging.started_at AS started_at,"
        " charging.ended_at AS ended_at, charging.energy_mwh AS energy_mwh,"
        " charging.amount_cents AS amount_cents"
        " FROM connectors plug LEFT JOIN sessions charging"
        " ON charging.connector_id = plug.id"
        " AND charging.status = 'completed'"
        " AND charging.ended_at >= ? AND charging.ended_at < ?"
        " ORDER BY plug.standard, plug.id, charging.id", bounds).fetchall()
    standards: dict[str, Record] = {}
    seen_plugs: dict[str, set[int]] = {}
    for util_row in util_rows:
        standard = str(util_row["standard"])
        standard_entry = standards.setdefault(standard, {
            "standard": standard, "connectors": 0, "sessions": 0,
            "energy_mwh": 0, "revenue_cents": 0, "duration_minutes": 0})
        plug_set = seen_plugs.setdefault(standard, set())
        if int(util_row["connector_id"]) not in plug_set:
            plug_set.add(int(util_row["connector_id"]))
            standard_entry["connectors"] = as_int(standard_entry, "connectors") + 1
        if util_row["session_id"] is None:
            continue  # standard with plugs but no completed session
        duration = int((parse_ts(str(util_row["ended_at"]))
                        - parse_ts(str(util_row["started_at"])))
                       .total_seconds() // 60)
        standard_entry["sessions"] = as_int(standard_entry, "sessions") + 1
        standard_entry["energy_mwh"] = (as_int(standard_entry, "energy_mwh")
                               + int(util_row["energy_mwh"]))
        standard_entry["revenue_cents"] = (as_int(standard_entry, "revenue_cents")
                                  + int(util_row["amount_cents"]))
        standard_entry["duration_minutes"] = as_int(standard_entry, "duration_minutes") + duration
    standard_ordered: list[Record] = []
    for standard_entry in standards.values():
        connectors = as_int(standard_entry, "connectors")
        duration = as_int(standard_entry, "duration_minutes")
        energy = as_int(standard_entry, "energy_mwh")
        standard_ordered.append({
            **standard_entry,
            "utilisation_permille": round_ratio(
                duration * 1000, connectors * period_minutes),
            "average_power_milli_kw": (round_ratio(energy * 60, duration * 1000)
                                       if duration else 0),
            "revenue_per_connector_cents": round_ratio(
                as_int(standard_entry, "revenue_cents"), connectors)})
    standard_ordered.sort(key=lambda standard_entry: (-as_int(standard_entry, "energy_mwh"),
                                    str(standard_entry["standard"])))
    return {
        "period": period_pair(util_start, util_end), "period_minutes": period_minutes,
        "standards": standard_ordered,
        "standard_count": len(standard_ordered),
        "connectors": sum(as_int(e, "connectors") for e in standard_ordered),
        "sessions": sum(as_int(e, "sessions") for e in standard_ordered),
        "energy_mwh": sum(as_int(e, "energy_mwh") for e in standard_ordered),
        "basis": "plugged minutes over connector-minutes in period",
    }
