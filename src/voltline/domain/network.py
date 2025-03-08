"""Charge-point liveness and site capacity planning.

Heartbeats are the liveness signal from the field: recording one brings
an offline charge point back online (but never overrides faulted or
maintenance states, which need a human decision), and a sweep takes
charge points whose heartbeat is stale offline so drivers are not sent
to dead hardware. Capacity planning is exact integer arithmetic over
connector ratings against the grid connection.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from voltline.domain.common import apply, as_int, load, require_status, require_text
from voltline.errors import ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment

DEFAULT_STALE_MINUTES = 30


def record_heartbeat(
    conn: sqlite3.Connection,
    charge_point_id: int,
    *,
    actor: str,
    moment: datetime | None = None,
    firmware_version: str | None = None,
) -> Record:
    moment = resolve_moment(moment)
    with transaction(conn):
        heartbeat_point = load(conn, "charge_point", charge_point_id)
        require_status(
            heartbeat_point, "charge_point",
            ("online", "offline", "faulted", "maintenance"), "heartbeat",
        )
        heartbeat_values: dict[str, object] = {"last_heartbeat_at": format_ts(moment)}
        if firmware_version is not None:
            firmware_version = require_text(
                firmware_version, 'firmware version must not be blank', code='blank_value')
            heartbeat_values["firmware_version"] = firmware_version.strip()
        if heartbeat_point["status"] == "offline":
            heartbeat_values["status"] = "online"
        return apply(conn, "charge_point", charge_point_id, actor, **heartbeat_values)


def sweep_stale_charge_points(
    conn: sqlite3.Connection,
    *,
    actor: str,
    moment: datetime | None = None,
    stale_minutes: int = DEFAULT_STALE_MINUTES,
) -> Record:
    """Take online charge points with a stale heartbeat offline."""
    if stale_minutes < 1:
        raise ValidationError("stale threshold must be positive", code="bad_threshold")
    moment = resolve_moment(moment)
    cutoff = format_ts(moment - timedelta(minutes=stale_minutes))
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM charge_points WHERE status = 'online'"
            " AND (last_heartbeat_at IS NULL OR last_heartbeat_at < ?)"
            " ORDER BY id",
            (cutoff,),
        ).fetchall()
        for row in rows:
            apply(conn, "charge_point", as_int(row, "id"), actor, status="offline")
    return {
        "taken_offline": [as_int(row, "id") for row in rows],
        "stale_minutes": stale_minutes,
        "at": format_ts(moment),
    }


def site_availability(conn: sqlite3.Connection, site_id: int) -> Record:
    """Connector availability at a site, by status and standard."""
    availability_site = load(conn, "site", site_id)
    rows = conn.execute(
        "SELECT c.status AS status, c.standard AS standard,"
        " COUNT(*) AS connectors, COALESCE(SUM(c.max_power_kw), 0) AS power_kw"
        " FROM connectors c"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " WHERE cp.site_id = ?"
        " GROUP BY c.status, c.standard ORDER BY c.status, c.standard",
        (site_id,),
    ).fetchall()
    breakdown = [dict(row) for row in rows]
    total = sum(as_int(row, "connectors") for row in breakdown)
    available = sum(
        as_int(row, "connectors") for row in breakdown if row["status"] == "available"
    )
    available_kw = sum(
        as_int(row, "power_kw") for row in breakdown if row["status"] == "available"
    )
    installed_kw = sum(as_int(row, "power_kw") for row in breakdown)
    return {
        "site_id": site_id,
        "site_code": availability_site["code"],
        "connectors": total,
        "available_connectors": available,
        "available_kw": available_kw,
        "installed_kw": installed_kw,
        "grid_capacity_kw": as_int(availability_site, "grid_capacity_kw"),
        "breakdown": breakdown,
    }


def capacity_plan(
    conn: sqlite3.Connection,
    site_id: int,
    *,
    additional_connectors: int,
    connector_kw: int,
) -> Record:
    """Whether more connectors fit the grid connection, exactly.

    ``max_additional`` is how many connectors of the proposed rating
    could still be added before installed power exceeds the grid cap;
    load management can curtail below installed power, so exceeding the
    cap is reported as a planning fact, not refused.
    """
    if additional_connectors < 0:
        raise ValidationError(
            "additional connectors must not be negative", code="negative_count"
        )
    if connector_kw < 1:
        raise ValidationError("connector rating must be positive", code="bad_rating")
    availability = site_availability(conn, site_id)
    installed = as_int(availability, "installed_kw")
    grid = as_int(availability, "grid_capacity_kw")
    projected = installed + additional_connectors * connector_kw
    headroom = grid - installed
    return {
        "site_id": site_id,
        "grid_capacity_kw": grid,
        "installed_kw": installed,
        "installed_connectors": availability["connectors"],
        "proposed_connectors": additional_connectors,
        "proposed_kw_each": connector_kw,
        "projected_kw": projected,
        "headroom_kw": headroom,
        "fits_grid": projected <= grid,
        "max_additional_at_rating": headroom // connector_kw if headroom > 0 else 0,
        "oversubscription_permille": (projected * 1000) // grid if grid else 0,
    }
