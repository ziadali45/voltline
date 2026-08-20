"""Site load management: current load, caps and curtailment plans.

A connector's contribution to site load is its rated power capped by
the vehicle's acceptance rate when a vehicle is known. Caps come from
the site's grid connection, tightened by any active load event covering
the moment. Curtailment plans split the cap exactly across active
sessions (integer kW, remainder to the earliest sessions) so the plan
sums to the cap rather than approximately to it.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import apply_many, as_int, insert, load, transition
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, validate_window

# Active sessions at a site with their effective power draw, one query.
_ACTIVE_AT_SITE = """
SELECT s.id AS session_id, s.connector_id AS connector_id,
       MIN(c.max_power_kw, COALESCE(v.max_charge_kw, c.max_power_kw)) AS draw_kw,
       s.started_at AS started_at
FROM sessions s
JOIN connectors c ON c.id = s.connector_id
JOIN charge_points cp ON cp.id = c.charge_point_id
LEFT JOIN vehicles v ON v.id = s.vehicle_id
WHERE cp.site_id = ? AND s.status = 'active'
ORDER BY s.started_at, s.id
"""


def active_sessions_at_site(conn: sqlite3.Connection, site_id: int) -> list[Record]:
    rows = conn.execute(_ACTIVE_AT_SITE, (site_id,)).fetchall()
    return [dict(row) for row in rows]


def site_load_kw(conn: sqlite3.Connection, site_id: int) -> int:
    return sum(as_int(row, "draw_kw") for row in active_sessions_at_site(conn, site_id))


def effective_cap_kw(conn: sqlite3.Connection, site: Record, moment: datetime) -> int:
    """Grid capacity tightened by the strictest covering load event."""
    cap = as_int(site, "grid_capacity_kw")
    stamp = format_ts(moment)
    row = conn.execute(
        "SELECT MIN(cap_kw) AS cap FROM load_events"
        " WHERE site_id = ? AND status IN ('scheduled', 'active')"
        " AND starts_at <= ? AND ends_at > ?",
        (as_int(site, "id"), stamp, stamp),
    ).fetchone()
    if row is not None and row["cap"] is not None:
        cap = min(cap, int(row["cap"]))
    return cap


def assert_capacity_for(
    conn: sqlite3.Connection, site: Record, connector: Record, moment: datetime
) -> None:
    cap = effective_cap_kw(conn, site, moment)
    projected = site_load_kw(conn, as_int(site, "id")) + as_int(connector, "max_power_kw")
    if projected > cap:
        raise ConflictError(
            f"site {site['id']} load would reach {projected} kW, above cap {cap} kW",
            code="load_cap",
        )


def _site_load(
    conn: sqlite3.Connection, site_id: int, moment: datetime
) -> tuple[Record, list[Record], int, int]:
    """Site, its active sessions, total draw and effective cap, once."""
    loaded_site = load(conn, "site", site_id)
    sessions = active_sessions_at_site(conn, site_id)
    load_kw = sum(as_int(row, "draw_kw") for row in sessions)
    return loaded_site, sessions, load_kw, effective_cap_kw(conn, loaded_site, moment)


def _load_snapshot(site_id: int, cap: int, load_kw: int) -> Record:
    """The site/cap/load triple every load answer starts from."""
    return {"site_id": site_id, "effective_cap_kw": cap, "load_kw": load_kw}


def load_status(conn: sqlite3.Connection, site_id: int, moment: datetime) -> Record:
    site, sessions, load_kw, cap = _site_load(conn, site_id, moment)
    return {
        **_load_snapshot(site_id, cap, load_kw),
        "at": format_ts(moment),
        "grid_capacity_kw": as_int(site, "grid_capacity_kw"),
        "headroom_kw": cap - load_kw,
        "active_sessions": len(sessions),
        "over_cap": load_kw > cap,
    }


def curtailment_plan(conn: sqlite3.Connection, site_id: int, moment: datetime) -> Record:
    """Per-session kW caps summing exactly to the effective site cap."""
    _site, sessions, load_kw, cap = _site_load(conn, site_id, moment)
    if not sessions or load_kw <= cap:
        return {
            **_load_snapshot(site_id, cap, load_kw),
            "curtailment_needed": False,
            "allocations": [
                {"session_id": row["session_id"], "cap_kw": as_int(row, "draw_kw")}
                for row in sessions
            ],
        }
    caps = _allocate(cap, [as_int(row, "draw_kw") for row in sessions])
    allocations = [
        {
            "session_id": row["session_id"],
            "connector_id": row["connector_id"],
            "draw_kw": as_int(row, "draw_kw"),
            "cap_kw": allocated,
        }
        for row, allocated in zip(sessions, caps, strict=True)
    ]
    return {
        **_load_snapshot(site_id, cap, load_kw),
        "curtailment_needed": True,
        "reduction_kw": load_kw - cap,
        "allocations": allocations,
    }


def _allocate(cap: int, draws: list[int]) -> list[int]:
    """Water-filling fair share: caps sum exactly to ``cap``.

    Each session gets an equal share of what remains, capped at its
    draw; surplus from sessions drawing less than their share is
    redistributed to the rest instead of being stranded.
    """
    caps = [0] * len(draws)
    remaining = cap
    open_indexes = [i for i, draw in enumerate(draws) if draw > 0]
    while remaining > 0 and open_indexes:
        share, extra = divmod(remaining, len(open_indexes))
        still_open = []
        for position, index in enumerate(open_indexes):
            offer = share + (1 if position < extra else 0)
            room = draws[index] - caps[index]
            granted = min(offer, room)
            caps[index] += granted
            remaining -= granted
            if caps[index] < draws[index]:
                still_open.append(index)
        if len(still_open) == len(open_indexes) and share == 0:
            break  # remaining < open sessions: extras already granted
        open_indexes = still_open
    return caps


def create_load_event(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    starts_at: datetime,
    ends_at: datetime,
    cap_kw: int,
    reason: str,
) -> Record:
    validate_window(starts_at, ends_at, field="load event window", max_minutes=7 * 24 * 60)
    if cap_kw < 0:
        raise ValidationError("cap must not be negative", code="negative_cap")
    with transaction(conn):
        event_site = load(conn, "site", site_id)
        if cap_kw > as_int(event_site, "grid_capacity_kw"):
            raise ValidationError(
                "load event cap exceeds the site grid capacity", code="cap_above_grid"
            )
        return insert(
            conn,
            "load_event",
            actor,
            site_id=site_id,
            starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at),
            cap_kw=cap_kw,
            reason=reason,
            status="scheduled",
        )


def set_load_event_status(
    conn: sqlite3.Connection, event_id: int, target: str, *, actor: str
) -> Record:
    allowed = {
        "active": ("scheduled",),
        "completed": ("scheduled", "active"),
        "cancelled": ("scheduled", "active"),
    }
    if target not in allowed:
        raise ValidationError(f"unknown load event target {target!r}", code="bad_target")
    return transition(
        conn,
        "load_event",
        event_id,
        actor=actor,
        allowed=allowed[target],
        target=target,
        verb=f"mark {target}",
    )


def sweep_load_events(conn: sqlite3.Connection, *, actor: str, moment: datetime) -> Record:
    """Activate due events and complete elapsed ones, in one transaction."""
    stamp = format_ts(moment)
    with transaction(conn):
        due = conn.execute(
            "SELECT id FROM load_events WHERE status = 'scheduled'"
            " AND starts_at <= ? AND ends_at > ? ORDER BY id",
            (stamp, stamp),
        ).fetchall()
        elapsed = conn.execute(
            "SELECT id FROM load_events WHERE status IN ('scheduled', 'active')"
            " AND ends_at <= ? ORDER BY id",
            (stamp,),
        ).fetchall()
        apply_many(conn, "load_event", [int(row["id"]) for row in due], actor, status="active")
        apply_many(
            conn, "load_event", [int(row["id"]) for row in elapsed], actor, status="completed"
        )
    return {"activated": len(due), "completed": len(elapsed), "at": stamp}
