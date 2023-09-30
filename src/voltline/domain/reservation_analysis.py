"""Reservation analysis: duration bands, density, booking value.

Read models over reservation windows and outcomes. Held minutes are
whole minutes between start and end computed in SQL; cancelled and
expired bookings are counted where they say something about demand
and excluded where they would inflate utilisation.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def duration_bands(conn: sqlite3.Connection, duration_start: date,
                   duration_end: date) -> Record:
    """Bookings by held-window length, edges half-open in minutes.

    Bands are under 30 minutes, 30-60, 60-180 and 180-plus, selected
    by booking start in the period. Cancelled bookings stay in:
    a pattern of long cancelled holds is a policy signal, and the
    cancelled count per band makes it visible.
    """
    duration_window = period_bounds(duration_start, duration_end)
    rows = conn.execute(
        "SELECT CASE WHEN held < 30 THEN 'under_30m'"
        " WHEN held < 60 THEN '30_to_60m'"
        " WHEN held < 180 THEN '60_to_180m' ELSE '180m_plus' END AS band,"
        " COUNT(*) AS bookings, COALESCE(SUM(rb.held), 0) AS held_minutes,"
        " COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents FROM ("
        " SELECT status, hold_fee_cents,"
        " CAST((julianday(ends_at) - julianday(starts_at)) * 1440"
        " AS INTEGER) AS held FROM reservations"
        " WHERE starts_at >= ? AND starts_at < ?) rb GROUP BY band",
        duration_window).fetchall()
    duration_found = {str(r["band"]): dict(r) for r in rows}
    total_bookings = sum(as_int(r, "bookings") for r in duration_found.values())
    duration_rows: list[Record] = []
    for label in ("under_30m", "30_to_60m", "60_to_180m", "180m_plus"):
        cell = duration_found.get(label, {"bookings": 0, "held_minutes": 0,
                                 "cancelled": 0, "no_show": 0,
                                 "completed": 0, "hold_fees_cents": 0})
        duration_bookings = as_int(cell, "bookings")
        duration_rows.append({
            "band": label, "bookings": duration_bookings,
            "held_minutes": as_int(cell, "held_minutes"),
            "cancelled": as_int(cell, "cancelled"),
            "no_show": as_int(cell, "no_show"),
            "completed": as_int(cell, "completed"),
            "hold_fees_cents": as_int(cell, "hold_fees_cents"),
            "booking_share_permille": permille_of(duration_bookings, total_bookings),
            "average_held_milli_minutes": average_milli(
                as_int(cell, "held_minutes"), duration_bookings)
            if duration_bookings else 0})
    return {
        "period": period_pair(duration_start, duration_end), "bands": duration_rows,
        "bookings": total_bookings,
        "held_minutes": sum(as_int(r, "held_minutes") for r in duration_rows),
        "hold_fees_cents": sum(as_int(r, "hold_fees_cents") for r in duration_rows),
    }
