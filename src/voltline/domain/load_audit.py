"""Load audit read models: event overlaps, peak profile, compliance.

These reconstruct what happened from stored sessions and load events;
a violation or overlap is reported as recorded history, never edited
to match the cap that should have applied.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, load, period_pair
from voltline.domain.load_insights import site_sessions
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def load_event_audit(conn: sqlite3.Connection, site_id: int, from_date: date,
                     to_date: date) -> Record:
    """Load events in a period: overlaps, strictest cap, capped share.

    Cancelled events never capped anything and are excluded. Union
    minutes merge overlapping windows so double-capped time counts
    once toward the capped share of the period.
    """
    audit_site = load(conn, "site", site_id)
    audit_start, audit_end = period_bounds(from_date, to_date)
    audit_window_start, audit_window_end = parse_ts(audit_start), parse_ts(audit_end)
    audit_events = [dict(row) for row in conn.execute(
        "SELECT id, starts_at, ends_at, cap_kw, reason, status FROM load_events"
        " WHERE site_id = ? AND status != 'cancelled'"
        " AND starts_at < ? AND ends_at > ? ORDER BY starts_at, id",
        (site_id, audit_end, audit_start)).fetchall()]
    clipped: list[tuple[datetime, datetime, Record]] = []
    for event in audit_events:
        begin = max(audit_window_start, parse_ts(str(event["starts_at"])))
        finish = min(audit_window_end, parse_ts(str(event["ends_at"])))
        event["clipped_minutes"] = int((finish - begin).total_seconds()) // 60
        clipped.append((begin, finish, event))
    union_minutes = 0
    union_start: datetime | None = None
    union_end: datetime | None = None
    for begin, finish, _event in sorted(clipped):
        if union_start is None or union_end is None or begin > union_end:
            if union_end is not None and union_start is not None:
                union_minutes += int(
                    (union_end - union_start).total_seconds()) // 60
            union_start, union_end = begin, finish
        else:
            union_end = max(union_end, finish)
    if union_start is not None and union_end is not None:
        union_minutes += int((union_end - union_start).total_seconds()) // 60
    pairs = []
    for left in range(len(clipped)):
        for right in range(left + 1, len(clipped)):
            overlap_start = max(clipped[left][0], clipped[right][0])
            overlap_end = min(clipped[left][1], clipped[right][1])
            if overlap_end > overlap_start:
                pairs.append({
                    "event_ids": [as_int(clipped[left][2], "id"),
                                  as_int(clipped[right][2], "id")],
                    "overlap_minutes": int((overlap_end - overlap_start)
                                           .total_seconds()) // 60,
                    "strictest_cap_kw": min(as_int(clipped[left][2], "cap_kw"),
                                            as_int(clipped[right][2], "cap_kw"))})
    period_minutes = int((audit_window_end - audit_window_start).total_seconds()) // 60
    return {
        "site_id": site_id, "site_code": audit_site["code"],
        "period": period_pair(from_date, to_date), "event_count": len(audit_events),
        "grid_capacity_kw": as_int(audit_site, "grid_capacity_kw"),
        "union_capped_minutes": union_minutes,
        "period_minutes": period_minutes, "capped_permille": round_ratio(
            union_minutes * 1000, period_minutes),
        "min_cap_kw": min((as_int(event, "cap_kw") for event in audit_events),
                          default=None),
        "overlapping_pairs": pairs, "events": audit_events,
    }


def peak_profile(conn: sqlite3.Connection, site_id: int, start_date: date,
                 end_date: date) -> Record:
    """Completed charging by start hour, all 24 hours present.

    Energy share is permille of the site's completed energy in the
    period; the peak hour is the greatest energy hour, earliest on a
    tie, so the answer is deterministic.
    """
    peak_site = load(conn, "site", site_id)
    peak_start, peak_end = period_bounds(start_date, end_date)
    rows = conn.execute(
        "SELECT CAST(strftime('%H', s.started_at) AS INTEGER) AS hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(s.idle_minutes), 0) AS idle_minutes"
        " FROM sessions s JOIN connectors connector"
        " ON connector.id = s.connector_id"
        " JOIN charge_points point ON point.id = connector.charge_point_id"
        " WHERE point.site_id = ? AND s.status = 'completed'"
        " AND s.ended_at >= ? AND s.ended_at < ? GROUP BY hour",
        (site_id, peak_start, peak_end)).fetchall()
    found = {int(row["hour"]): dict(row) for row in rows}
    total_energy = sum(as_int(row, "energy_mwh") for row in found.values())
    hours = []
    for hour in range(24):
        entry = found.get(hour, {"hour": hour, "sessions": 0, "energy_mwh": 0,
                                 "revenue_cents": 0, "idle_minutes": 0})
        sessions = as_int(entry, "sessions")
        entry["average_amount_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"), sessions) if sessions else 0
        entry["energy_share_permille"] = round_ratio(
            as_int(entry, "energy_mwh") * 1000, total_energy) if total_energy else 0
        hours.append(entry)
    peak = max(hours, key=lambda row: (as_int(row, "energy_mwh"),
                                       -as_int(row, "hour")))
    return {
        "site_id": site_id, "site_code": peak_site["code"],
        "period": period_pair(start_date, end_date), "hours": hours,
        "sessions": sum(as_int(row, "sessions") for row in hours),
        "energy_mwh": total_energy,
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in hours),
        "peak_hour": as_int(peak, "hour") if total_energy else None,
        "peak_hour_energy_mwh": as_int(peak, "energy_mwh"),
    }


def cap_compliance(conn: sqlite3.Connection, site_id: int,
                   begin_date: date, finish_date: date) -> Record:
    """Whether concurrent draw at each session start respected the cap.

    Starts are refused above cap when they happen, so a violation
    means a cap event was recorded afterwards covering that start, or
    history was imported past the guard. Either way it is named.
    """
    checked_site = load(conn, "site", site_id)
    check_start, check_end = period_bounds(begin_date, finish_date)
    sessions = [session for session in site_sessions(
        conn, site_id, check_start, check_end)
        if check_start <= str(session["started_at"]) < check_end]
    compliance_events = [dict(row) for row in conn.execute(
        "SELECT id, starts_at, ends_at, cap_kw FROM load_events cap_event"
        " WHERE cap_event.site_id = ? AND cap_event.status != 'cancelled'"
        " AND cap_event.starts_at < ? AND cap_event.ends_at > ?"
        " ORDER BY cap_event.starts_at, cap_event.id",
        (site_id, check_end, check_start)).fetchall()]
    compliance_points: list[tuple[datetime, int]] = []
    for session in sessions:
        compliance_points.append((parse_ts(str(session["started_at"])),
                       as_int(session, "draw_kw")))
        if session["ended_at"]:
            compliance_points.append((parse_ts(str(session["ended_at"])),
                           -as_int(session, "draw_kw")))
    compliance_points.sort(key=lambda point: (point[0], point[1]))
    grid = as_int(checked_site, "grid_capacity_kw")
    violations = []
    current = pointer = 0
    for session in sorted(sessions, key=lambda row: str(row["started_at"])):
        begin = parse_ts(str(session["started_at"]))
        while pointer < len(compliance_points) and compliance_points[pointer][0] <= begin:
            current += compliance_points[pointer][1]
            pointer += 1
        covering = [as_int(event, "cap_kw") for event in compliance_events
                    if parse_ts(str(event["starts_at"])) <= begin
                    < parse_ts(str(event["ends_at"]))]  # half-open cover
        cap = min([grid, *covering])
        if current > cap:
            violations.append({
                "session_id": as_int(session, "session_id"),
                "connector_id": as_int(session, "connector_id"),
                "started_at": session["started_at"],
                "draw_kw": as_int(session, "draw_kw"), "load_kw": current,
                "cap_kw": cap, "excess_kw": current - cap})
    return {
        "site_id": site_id, "site_code": checked_site["code"],
        "period": period_pair(begin_date, finish_date), "violations": violations,
        "checked_sessions": len(sessions),
        "compliant_sessions": len(sessions) - len(violations),
        "violation_count": len(violations),
        "max_excess_kw": max((as_int(row, "excess_kw") for row in violations),
                             default=0),
    }
