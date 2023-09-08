"""Reservation read models: availability, earliest slot, utilisation.

Overlap is half-open everywhere, matching booking: a window ending at
10:00 and another starting at 10:00 do not conflict. Only ``booked``
and ``checked_in`` reservations hold a connector; cancelled, expired,
no-show and completed rows are history and never block a slot.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, load, period_pair
from voltline.domain.reservations import conflicting_reservations
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, now_utc, parse_ts, period_bounds, validate_window

HELD_STATUSES = ("booked", "checked_in")


def _busy(conn: sqlite3.Connection, connector_id: int,
          starts: datetime, ends: datetime) -> list[tuple[int, datetime, datetime]]:
    return [(as_int(row, "id"), parse_ts(str(row["starts_at"])),
             parse_ts(str(row["ends_at"])))
            for row in conflicting_reservations(conn, connector_id, starts, ends)]


def availability_window(
    conn: sqlite3.Connection, connector_id: int, *, starts_at: datetime,
    ends_at: datetime, slot_minutes: int = 30,
) -> Record:
    """Free/busy slots across a window at a chosen granularity.

    A slot is busy when any held reservation overlaps it, even
    partially: at slot granularity that is the honest answer for a
    driver deciding whether to book, and the reservation ids are
    named so the operator can see exactly what blocks each slot.
    """
    if not 5 <= slot_minutes <= 240:
        raise ValidationError("slot minutes must be between 5 and 240",
                              code="bad_slot")
    validate_window(starts_at, ends_at, field="availability window",
                    max_minutes=7 * 24 * 60)
    window_connector = load(conn, "connector", connector_id)
    busy = _busy(conn, connector_id, starts_at, ends_at)
    slots: list[Record] = []
    cursor = starts_at
    while cursor < ends_at:
        slot_end = min(cursor + timedelta(minutes=slot_minutes), ends_at)
        blockers = [held_id for held_id, lo, hi in busy if lo < slot_end and hi > cursor]
        slots.append({
            "starts_at": format_ts(cursor), "ends_at": format_ts(slot_end),
            "status": "busy" if blockers else "free",
            "reservation_ids": blockers,
        })
        cursor = slot_end
    free = sum(int((parse_ts(str(s["ends_at"])) - parse_ts(str(s["starts_at"])))
                   .total_seconds()) // 60
               for s in slots if s["status"] == "free")
    total = int((ends_at - starts_at).total_seconds()) // 60
    return {
        "connector_id": connector_id, "label": window_connector["label"],
        "connector_status": window_connector["status"], "slot_minutes": slot_minutes,
        "slots": slots, "free_minutes": free, "busy_minutes": total - free,
        "free_permille": round_ratio(free * 1000, total) if total else 0,
    }


def earliest_slot(
    conn: sqlite3.Connection, connector_id: int, *, not_before: datetime,
    duration_minutes: int, search_days: int = 7,
) -> Record:
    """First gap of ``duration_minutes`` at or after ``not_before``.

    Held reservations are merged in start order and the cursor walks
    the gaps between them, so the answer is the true earliest fit,
    not the first slot on a fixed grid. A faulted or offline
    connector refuses loudly instead of promising a slot it cannot
    honour; ``found`` is false when the horizon holds no fit.
    """
    if not 5 <= duration_minutes <= 720:
        raise ValidationError("duration must be between 5 and 720 minutes",
                              code="bad_duration")
    if not 1 <= search_days <= 30:
        raise ValidationError("search days must be between 1 and 30",
                              code="bad_search")
    slot_connector = load(conn, "connector", connector_id)
    if slot_connector["status"] in {"faulted", "offline"}:
        raise StateError(
            f"connector {connector_id} is {slot_connector['status']};"
            " no slot can be promised",
            code="connector_unavailable",
        )
    horizon = not_before + timedelta(days=search_days)
    needed = timedelta(minutes=duration_minutes)
    cursor = not_before
    for _held_id, lo, hi in _busy(conn, connector_id, not_before, horizon):
        if lo - cursor >= needed:
            break
        cursor = max(cursor, hi)
    found = cursor + needed <= horizon
    return {
        "connector_id": connector_id, "duration_minutes": duration_minutes,
        "not_before": format_ts(not_before), "searched_until": format_ts(horizon),
        "found": found,
        "starts_at": format_ts(cursor) if found else None,
        "ends_at": format_ts(cursor + needed) if found else None,
    }


def reservation_utilisation(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> Record:
    """Booked minutes and outcomes per connector for reservations
    starting in the period.

    Held minutes count statuses that kept the connector reserved
    (booked, checked-in, completed, no-show); cancelled and expired
    holds released it and are reported only in the outcome counts.
    Occupancy is held minutes over period minutes in exact permille
    and is not clamped: overlapping history would show over 1000,
    which is itself a data-quality signal worth seeing.
    """
    period_minutes = ((period_end - period_start).days + 1) * 24 * 60
    rows = [dict(row) for row in conn.execute(
        "SELECT c.id AS connector_id, c.label AS label, si.code AS site_code,"
        " COUNT(r.id) AS reservations,"
        " SUM(CASE WHEN r.status IN ('booked', 'checked_in', 'completed',"
        "      'no_show') THEN CAST((julianday(r.ends_at)"
        "      - julianday(r.starts_at)) * 1440 AS INTEGER) ELSE 0 END)"
        "   AS held_minutes,"
        " SUM(CASE WHEN r.status = 'completed' THEN 1 ELSE 0 END) AS completed,"
        " SUM(CASE WHEN r.status = 'no_show' THEN 1 ELSE 0 END) AS no_shows,"
        " SUM(CASE WHEN r.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled"
        " FROM reservations r JOIN connectors c ON c.id = r.connector_id"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " JOIN sites si ON si.id = cp.site_id"
        " WHERE r.starts_at >= ? AND r.starts_at < ?"
        " GROUP BY c.id, c.label, si.code"
        " ORDER BY held_minutes DESC, c.id",
        period_bounds(period_start, period_end)).fetchall()]
    for row in rows:
        row["occupancy_permille"] = round_ratio(
            int(row["held_minutes"]) * 1000, period_minutes)
        decided = int(row["completed"]) + int(row["no_shows"])
        row["no_show_permille"] = round_ratio(
            int(row["no_shows"]) * 1000, decided) if decided else 0
    return {
        "period": period_pair(period_start, period_end), "connectors": rows,
        "period_minutes": period_minutes,
        "held_minutes": sum(int(r["held_minutes"]) for r in rows),
    }


def _status_totals(
    conn: sqlite3.Connection, sql: str, params: tuple[object, ...]
) -> dict[str, dict[str, int]]:
    """Map a status-grouped count/fee query to totals by status.

    Callers pass a literal query written in this module; values
    always travel as bound parameters, never string-built SQL.
    """
    return {str(row["status"]): {
        "reservations": int(row["n"]), "hold_fees_cents": int(row["fees"]),
    } for row in conn.execute(sql, params).fetchall()}


def customer_reservation_profile(
    conn: sqlite3.Connection, customer_id: int,
    *, moment: datetime | None = None,
) -> Record:
    """One customer's booking history: outcomes, fees, next booking.

    The no-show rate is over decided bookings (completed + no-show),
    the only denominator that means anything: a customer with three
    future bookings and one no-show is not a 25% no-show risk yet.
    The favourite connector is where they book most, ties broken by
    connector id so the answer is stable.
    """
    profile_customer = load(conn, "customer", customer_id)
    as_of = moment or now_utc()
    by_status = _status_totals(conn,
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(hold_fee_cents), 0) AS fees"
        " FROM reservations WHERE customer_id = ? GROUP BY status",
        (customer_id,))
    decided = sum(by_status.get(name, {}).get("reservations", 0)
                  for name in ("completed", "no_show"))
    no_shows = by_status.get("no_show", {}).get("reservations", 0)
    favourite = conn.execute(
        "SELECT connector_id, COUNT(*) AS n FROM reservations"
        " WHERE customer_id = ? GROUP BY connector_id"
        " ORDER BY n DESC, connector_id LIMIT 1",
        (customer_id,),
    ).fetchone()
    upcoming = conn.execute(
        "SELECT id, connector_id, starts_at, ends_at FROM reservations"
        " WHERE customer_id = ? AND status IN ('booked', 'checked_in')"
        " AND ends_at > ? ORDER BY starts_at, id LIMIT 1",
        (customer_id, format_ts(as_of)),
    ).fetchone()
    return {
        "customer_id": customer_id, "name": profile_customer["name"],
        "status": profile_customer["status"], "by_status": by_status,
        "total_reservations": sum(v["reservations"] for v in by_status.values()),
        "hold_fees_cents": sum(v["hold_fees_cents"] for v in by_status.values()),
        "no_show_permille": round_ratio(no_shows * 1000, decided) if decided else 0,
        "favourite_connector_id": int(favourite["connector_id"]) if favourite else None,
        "next_booking": dict(upcoming) if upcoming else None,
    }


def conflict_check(
    conn: sqlite3.Connection, connector_id: int, *, starts_at: datetime,
    ends_at: datetime,
) -> Record:
    """Whether a window can be booked, and exactly what blocks it.

    Booking itself refuses with the first conflict only; this check
    names every overlapping held reservation with its overlap in
    minutes, plus the nearest held bookings either side, so an
    operator can offer the driver the closest workable alternative
    instead of a bare refusal.
    """
    validate_window(starts_at, ends_at, field="reservation window",
                    max_minutes=12 * 60)
    load(conn, "connector", connector_id)
    conflicts = []
    for reservation_id, lo, hi in _busy(conn, connector_id, starts_at, ends_at):
        overlap_start, overlap_end = max(lo, starts_at), min(hi, ends_at)
        conflicts.append({
            "reservation_id": reservation_id,
            "starts_at": format_ts(lo), "ends_at": format_ts(hi),
            "overlap_minutes": int(
                (overlap_end - overlap_start).total_seconds()) // 60,
        })
    neighbours = {}
    for label, sql, bound in (
        ("previous", "SELECT id, starts_at, ends_at FROM reservations"
         " WHERE connector_id = ? AND status IN ('booked', 'checked_in')"
         " AND ends_at <= ? ORDER BY ends_at DESC, id DESC LIMIT 1", starts_at),
        ("next", "SELECT id, starts_at, ends_at FROM reservations"
         " WHERE connector_id = ? AND status IN ('booked', 'checked_in')"
         " AND starts_at >= ? ORDER BY starts_at, id LIMIT 1", ends_at),
    ):
        row = conn.execute(sql, (connector_id, format_ts(bound))).fetchone()
        neighbours[label] = dict(row) if row else None
    return {
        "connector_id": connector_id,
        "window": [format_ts(starts_at), format_ts(ends_at)],
        "available": not conflicts, "conflicts": conflicts, **neighbours,
    }


def hold_fee_report(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> Record:
    """Hold fees for reservations starting in the period, by outcome.

    Fees split three ways: kept (completed or no-show — the hold did
    its job or the driver wasted it), released (cancelled or expired
    before the window) and pending (still booked or checked in).
    The site split shows where hold pricing actually bites.
    """
    bounds = period_bounds(period_start, period_end)
    by_status = _status_totals(conn,
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(hold_fee_cents), 0) AS fees"
        " FROM reservations WHERE starts_at >= ? AND starts_at < ?"
        " GROUP BY status", bounds)

    def total(statuses: tuple[str, ...]) -> int:
        return sum(by_status.get(name, {}).get("hold_fees_cents", 0)
                   for name in statuses)

    by_site = [dict(row) for row in conn.execute(
        "SELECT si.id AS site_id, si.code AS site_code,"
        " COUNT(r.id) AS reservations,"
        " COALESCE(SUM(r.hold_fee_cents), 0) AS hold_fees_cents"
        " FROM reservations r JOIN connectors c ON c.id = r.connector_id"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " JOIN sites si ON si.id = cp.site_id WHERE r.starts_at >= ?"
        " AND r.starts_at < ? GROUP BY si.id, si.code"
        " ORDER BY hold_fees_cents DESC, si.id", bounds).fetchall()]
    return {
        "period": period_pair(period_start, period_end), "by_site": by_site,
        "by_status": by_status,
        "kept_cents": total(("completed", "no_show")),
        "released_cents": total(("cancelled", "expired")),
        "pending_cents": total(HELD_STATUSES),
        "total_cents": sum(v["hold_fees_cents"] for v in by_status.values()),
    }
