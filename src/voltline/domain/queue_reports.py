"""Queue reporting: position, site snapshot and wait distribution.

Reports read the same entries and offers the operations write;
wait estimates come from fulfilled history at the site, never
from a configured guess, and report the median as absent when
no driver has completed the queue yet.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from statistics import median

from voltline.domain.common import as_int, as_str, load, require_status
from voltline.domain.queue_ops import policy_for, waiting_entries
from voltline.specs_queue import QUEUE_PRIORITIES
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds, resolve_moment

_OPEN_ENTRY_STATUSES = ("waiting", "offered", "accepted")


def _fulfilled_waits(
    conn: sqlite3.Connection, site_id: int, bounds: tuple[str, str] | None = None
) -> list[int]:
    sql = (
        "SELECT joined_at, closed_at FROM queue_entries"
        " WHERE site_id = ? AND status = 'fulfilled'"
        " AND closed_at IS NOT NULL"
    )
    params: tuple[object, ...] = (site_id,)
    if bounds is not None:
        sql += " AND closed_at >= ? AND closed_at < ?"
        params = (site_id, bounds[0], bounds[1])
    waits = []
    for row in conn.execute(sql, params).fetchall():
        delta = parse_ts(str(row["closed_at"])) - parse_ts(str(row["joined_at"]))
        waits.append(int(delta.total_seconds() // 60))
    return sorted(waits)


def queue_position(conn: sqlite3.Connection, entry_id: int, at: datetime | None = None) -> Record:
    """Place in line and a wait estimate from fulfilled history.

    The estimate multiplies the entries ahead by the site's
    median fulfilled wait, divided by the connectors currently
    in service; with no fulfilled history it reports the median
    as absent rather than inventing a number.
    """
    position_moment = resolve_moment(at)
    entry = load(conn, "queue_entry", entry_id)
    require_status(entry, "queue_entry", _OPEN_ENTRY_STATUSES, "report the position of")
    site_id = as_int(entry, "site_id")
    policy = policy_for(conn, site_id)
    priority_enabled = bool(policy["priority_enabled"]) if policy else True
    waiting = waiting_entries(conn, site_id, priority_enabled)
    # An offered or accepted entry already holds its connector, so
    # nobody is ahead of it; a waiting entry's place is its index
    # in queue order.
    ahead_count = 0
    if as_str(entry, "status") == "waiting":
        ahead_count = next(
            index for index, candidate in enumerate(waiting) if as_int(candidate, "id") == entry_id
        )
    waits = _fulfilled_waits(conn, site_id)
    median_wait = int(median(waits)) if waits else None
    in_service = conn.execute(
        "SELECT COUNT(*) AS n FROM connectors c"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " WHERE cp.site_id = ? AND cp.status = 'online'"
        " AND c.status IN ('available', 'charging', 'reserved')",
        (site_id,),
    ).fetchone()
    connectors = max(int(in_service["n"]), 1)
    estimate = ahead_count * median_wait // connectors if median_wait is not None else None
    waited = int((position_moment - parse_ts(as_str(entry, "joined_at"))).total_seconds() // 60)
    return {
        "queue_entry_id": entry_id,
        "site_id": site_id,
        "status": as_str(entry, "status"),
        "ahead": ahead_count,
        "position": ahead_count + 1,
        "waited_minutes": waited,
        "median_wait_minutes": median_wait,
        "estimated_wait_minutes": estimate,
        "connectors_in_service": connectors,
    }


def site_queue_report(conn: sqlite3.Connection, site_id: int, at: datetime | None = None) -> Record:
    """Snapshot of one site's queue: depth, age and offer outcomes."""
    queue_moment = resolve_moment(at)
    reported_site = load(conn, "site", site_id)
    policy = policy_for(conn, as_int(reported_site, "id"))
    by_status = {
        row["status"]: int(row["n"])
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM queue_entries WHERE site_id = ? GROUP BY status",
            (site_id,),
        ).fetchall()
    }
    waiting_by_priority = {
        row["priority"]: int(row["n"])
        for row in conn.execute(
            "SELECT priority, COUNT(*) AS n FROM queue_entries"
            " WHERE site_id = ? AND status = 'waiting' GROUP BY priority",
            (site_id,),
        ).fetchall()
    }
    oldest = conn.execute(
        "SELECT MIN(joined_at) AS joined FROM queue_entries"
        " WHERE site_id = ? AND status = 'waiting'",
        (site_id,),
    ).fetchone()
    oldest_wait = None
    if oldest is not None and oldest["joined"] is not None:
        oldest_wait = int((queue_moment - parse_ts(str(oldest["joined"]))).total_seconds() // 60)
    offers = {
        row["status"]: int(row["n"])
        for row in conn.execute(
            "SELECT o.status, COUNT(*) AS n FROM queue_offers o"
            " JOIN queue_entries e ON e.id = o.queue_entry_id"
            " WHERE e.site_id = ? GROUP BY o.status",
            (site_id,),
        ).fetchall()
    }
    answered = offers.get("accepted", 0) + offers.get("declined", 0)
    acceptance = (offers.get("accepted", 0) * 1000 // answered) if answered else None
    waits = _fulfilled_waits(conn, site_id)
    return {
        "site_id": site_id,
        "at": format_ts(queue_moment),
        "policy_status": as_str(policy, "status") if policy else "active",
        "entries_by_status": by_status,
        "waiting": by_status.get("waiting", 0),
        "waiting_by_priority": waiting_by_priority,
        "oldest_wait_minutes": oldest_wait,
        "offers_by_status": offers,
        "offer_acceptance_permille": acceptance,
        "fulfilled": len(waits),
        "median_wait_minutes": int(median(waits)) if waits else None,
    }


def wait_time_report(conn: sqlite3.Connection, start: date, end: date, site_id: int) -> Record:
    """Fulfilled wait distribution for one site over a period."""
    wait_site = load(conn, "site", site_id)
    waits = _fulfilled_waits(conn, as_int(wait_site, "id"), period_bounds(start, end))
    by_priority: dict[str, Record] = {}
    rows = conn.execute(
        "SELECT priority, joined_at, closed_at FROM queue_entries"
        " WHERE site_id = ? AND status = 'fulfilled'"
        " AND closed_at >= ? AND closed_at < ?",
        (site_id, *period_bounds(start, end)),
    ).fetchall()
    grouped: dict[str, list[int]] = {}
    for row in rows:
        delta = parse_ts(str(row["closed_at"])) - parse_ts(str(row["joined_at"]))
        grouped.setdefault(str(row["priority"]), []).append(int(delta.total_seconds() // 60))
    for priority in QUEUE_PRIORITIES:
        values = sorted(grouped.get(priority, []))
        by_priority[priority] = {
            "fulfilled": len(values),
            "median_wait_minutes": int(median(values)) if values else None,
            "longest_wait_minutes": values[-1] if values else None,
        }
    p90 = waits[min(len(waits) - 1, (len(waits) * 9) // 10)] if waits else None
    return {
        "site_id": site_id,
        "period": [start.isoformat(), end.isoformat()],
        "fulfilled": len(waits),
        "median_wait_minutes": int(median(waits)) if waits else None,
        "p90_wait_minutes": p90,
        "longest_wait_minutes": waits[-1] if waits else None,
        "by_priority": by_priority,
    }
