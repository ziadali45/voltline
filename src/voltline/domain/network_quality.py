"""Network quality: connector downtime, firmware mix, asset age."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, count_by, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def connector_downtime(conn: sqlite3.Connection, downtime_start: date,
                       downtime_end: date, limit: int = 21) -> Record:
    """Fault downtime per connector, intervals merged before summing.

    A connector fault downs that plug; a charge-point fault with no
    connector downs every plug on the point. Unresolved faults run
    to the period end. Overlapping faults on one plug are merged so
    availability can never go negative from double counting.
    """
    validate_limit(limit, maximum=151)
    bounds = period_bounds(downtime_start, downtime_end)
    period_minutes = int((parse_ts(bounds[1]) - parse_ts(bounds[0]))
                         .total_seconds() // 60)
    downtime_rows = conn.execute(
        "SELECT plug.id AS connector_id, plug.label AS label,"
        " plug.standard AS standard, plug.status AS connector_status,"
        " unit.serial AS serial, depot.code AS site_code,"
        " defect.id AS fault_id, defect.reported_at AS reported_at,"
        " defect.resolved_at AS resolved_at, defect.severity AS severity,"
        " defect.connector_id AS fault_connector_id"
        " FROM connectors plug JOIN charge_points unit"
        " ON unit.id = plug.charge_point_id JOIN sites depot"
        " ON depot.id = unit.site_id"
        " LEFT JOIN faults defect ON defect.reported_at < ?"
        " AND (defect.resolved_at IS NULL OR defect.resolved_at > ?)"
        " AND (defect.connector_id = plug.id"
        "   OR (defect.connector_id IS NULL"
        "       AND defect.charge_point_id = plug.charge_point_id))"
        " ORDER BY plug.id, defect.reported_at, defect.id",
        (bounds[1], bounds[0])).fetchall()
    plugs: dict[int, Record] = {}
    intervals: dict[int, list[tuple[datetime, datetime]]] = {}
    for downtime_row in downtime_rows:
        plug_id = int(downtime_row["connector_id"])
        plugs.setdefault(plug_id, {
            "connector_id": plug_id, "label": downtime_row["label"],
            "standard": downtime_row["standard"],
            "connector_status": downtime_row["connector_status"],
            "serial": downtime_row["serial"],
            "site_code": downtime_row["site_code"],
            "faults": 0, "connector_faults": 0, "charge_point_faults": 0,
            "open_faults": 0})
        if downtime_row["fault_id"] is None:
            continue  # plug with no overlapping fault
        plug_entry = plugs[plug_id]
        plug_entry["faults"] = as_int(plug_entry, "faults") + 1
        scope_key = ("connector_faults" if downtime_row["fault_connector_id"]
                     else "charge_point_faults")
        plug_entry[scope_key] = as_int(plug_entry, scope_key) + 1
        if downtime_row["resolved_at"] is None:
            plug_entry["open_faults"] = as_int(plug_entry, "open_faults") + 1
        fault_start = max(parse_ts(str(downtime_row["reported_at"])),
                          parse_ts(bounds[0]))
        fault_end = min(
            parse_ts(str(downtime_row["resolved_at"]))
            if downtime_row["resolved_at"] else parse_ts(bounds[1]),
            parse_ts(bounds[1]))
        if fault_end > fault_start:
            intervals.setdefault(plug_id, []).append((fault_start, fault_end))
    downtime_ordered: list[Record] = []
    for plug_id, plug_entry in plugs.items():
        downtime_minutes_total = 0
        merged_until: datetime | None = None
        for interval_start, interval_end in sorted(intervals.get(plug_id, [])):
            overlap_start = max(interval_start, merged_until or interval_start)
            if interval_end > overlap_start:
                downtime_minutes_total += int(
                    (interval_end - overlap_start).total_seconds() // 60)
                merged_until = interval_end
        downtime_ordered.append({
            **plug_entry, "downtime_minutes": downtime_minutes_total,
            "period_minutes": period_minutes, "availability_permille": round_ratio(
                (period_minutes - downtime_minutes_total) * 1000, period_minutes)})
    downtime_ordered.sort(key=lambda plug_entry: (-as_int(plug_entry, "downtime_minutes"),
                                    as_int(plug_entry, "connector_id")))
    return {
        "period": period_pair(downtime_start, downtime_end),
        "connectors": downtime_ordered[:limit], "connector_count": len(downtime_ordered),
        "connectors_with_downtime": sum(
            1 for plug_entry in downtime_ordered if as_int(plug_entry, "downtime_minutes")),
        "total_downtime_minutes": sum(
            as_int(plug_entry, "downtime_minutes") for plug_entry in downtime_ordered),
        "limit": limit, "truncated": len(downtime_ordered) > limit,
        "basis": "fault intervals merged; point faults down every plug",
    }
