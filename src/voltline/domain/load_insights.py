"""Load read models: headroom timelines, demand peaks, cap compliance.

Draw is a connector's rating capped by the vehicle's acceptance rate,
matching load management. Intervals are half-open: a session ending
at 11:00 and another starting at 11:00 never stack.
"""

from __future__ import annotations

import itertools
import sqlite3
from datetime import date, datetime, timedelta
from typing import cast

from voltline.domain.common import as_int, load, period_pair
from voltline.domain.loadmgmt import curtailment_plan, site_load_kw
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds


def headroom_timeline(conn: sqlite3.Connection, site_id: int,
                      starts_at: datetime, hours: int = 24) -> Record:
    """Cap and headroom segments over a window at the current load.

    Segment edges are load-event starts/ends clipped to the window;
    the cap in a segment is the grid capacity tightened by the
    strictest covering event. Load is held at its current value, so
    this answers "if nothing changes, when do we breach?".
    """
    if not 1 <= hours <= 168:
        raise ValidationError("hours must be between 1 and 168", code="bad_hours")
    timeline_site = load(conn, "site", site_id)
    window_end = starts_at + timedelta(hours=hours)
    timeline_events = [dict(row) for row in conn.execute(
        "SELECT event.id, event.starts_at, event.ends_at, event.cap_kw,"
        " event.reason FROM load_events event"
        " WHERE event.site_id = ? AND event.status IN ('scheduled', 'active')"
        " AND event.ends_at > ? AND event.starts_at < ?"
        " ORDER BY event.starts_at, event.id",
        (site_id, format_ts(starts_at), format_ts(window_end))).fetchall()]
    edges = {starts_at, window_end}
    for event in timeline_events:
        edges.add(max(starts_at, parse_ts(str(event["starts_at"]))))
        edges.add(min(window_end, parse_ts(str(event["ends_at"]))))
    ordered = sorted(edges)
    timeline_grid = as_int(timeline_site, "grid_capacity_kw")
    current_load = site_load_kw(conn, site_id)
    segments = []
    for seg_start, seg_end in itertools.pairwise(ordered):
        covering = [event for event in timeline_events
                    if parse_ts(str(event["starts_at"])) <= seg_start
                    < parse_ts(str(event["ends_at"]))]
        cap = min([timeline_grid, *(as_int(event, "cap_kw") for event in covering)])
        segments.append({
            "starts_at": format_ts(seg_start), "ends_at": format_ts(seg_end),
            "minutes": int((seg_end - seg_start).total_seconds()) // 60,
            "cap_kw": cap, "headroom_kw": cap - current_load,
            "over_cap": current_load > cap,
            "limiting_event_ids": [as_int(event, "id") for event in covering
                                   if as_int(event, "cap_kw") == cap]})
    caps = [as_int(segment, "cap_kw") for segment in segments]
    return {
        "site_id": site_id, "site_code": timeline_site["code"],
        "window": [format_ts(starts_at), format_ts(window_end)],
        "hours": hours, "grid_capacity_kw": timeline_grid,
        "current_load_kw": current_load, "min_cap_kw": min(caps),
        "max_cap_kw": max(caps),
        "over_cap_segments": sum(1 for segment in segments if segment["over_cap"]),
        "segments": segments,
    }


def curtailment_impact(conn: sqlite3.Connection, site_id: int,
                       moment: datetime) -> Record:
    """What curtailment costs each active session, per hour.

    Reduction is draw minus allocated cap from the fair-share plan;
    hourly revenue impact values the shortfall energy at the
    session's tariff energy rate, exactly, with no fee component.
    """
    plan = curtailment_plan(conn, site_id, moment)
    rates = {int(row["session_id"]): dict(row) for row in conn.execute(
        "SELECT session.id AS session_id, session.connector_id AS connector_id,"
        " session.started_at AS started_at, t.energy_rate_cents_per_kwh AS rate"
        " FROM sessions session JOIN connectors plug"
        " ON plug.id = session.connector_id"
        " JOIN charge_points station ON station.id = plug.charge_point_id"
        " JOIN tariffs t ON t.id = session.tariff_id"
        " WHERE station.site_id = ? AND session.status = 'active'", (site_id,)).fetchall()}
    rows = []
    for allocation in cast(list[Record], plan["allocations"]):
        session_id = as_int(allocation, "session_id")
        cap = as_int(allocation, "cap_kw")
        draw = as_int(allocation, "draw_kw") if "draw_kw" in allocation else cap
        reduction = draw - cap
        rate = int(rates[session_id]["rate"])
        rows.append({
            "session_id": session_id, "connector_id": int(rates[session_id]["connector_id"]),
            "started_at": rates[session_id]["started_at"],
            "draw_kw": draw, "cap_kw": cap, "reduction_kw": reduction,
            "reduction_permille": round_ratio(reduction * 1000, draw) if draw else 0,
            "hourly_shortfall_kwh": reduction,
            "hourly_revenue_impact_cents": reduction * rate})
    return {
        "site_id": site_id, "at": format_ts(moment),
        "effective_cap_kw": plan["effective_cap_kw"],
        "load_kw": plan["load_kw"],
        "curtailment_needed": plan["curtailment_needed"],
        "sessions_affected": sum(1 for row in rows if row["reduction_kw"] > 0),
        "total_reduction_kw": sum(as_int(row, "reduction_kw") for row in rows),
        "hourly_revenue_impact_cents": sum(
            as_int(row, "hourly_revenue_impact_cents") for row in rows),
        "allocations": rows,
    }
