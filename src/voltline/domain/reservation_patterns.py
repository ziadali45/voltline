"""Reservation patterns: start hours and hold-fee outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def start_hour_profile(conn: sqlite3.Connection, profile_start: date, profile_end: date) -> Record:
    """Bookings by start hour, all 24 hours always present.

    Held minutes follow the start hour even when a booking runs past
    midnight, which is how staffing and hold-fee policy see demand.
    Cancelled bookings count toward demand but their held minutes
    are reported apart from live holds.
    """
    profile_window = period_bounds(profile_start, profile_end)
    hour_grouped = {int(r["start_hour"]): dict(r) for r in conn.execute(
        "SELECT CAST(strftime('%H', rh.starts_at) AS INTEGER) AS start_hour,"
        " COUNT(*) AS bookings,"
        " COALESCE(SUM(rh.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rh.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(CAST(ROUND((julianday(rh.ends_at) - julianday(rh.starts_at))"
        " * 1440) AS INTEGER)), 0) AS held_minutes,"
        " COALESCE(SUM(rh.hold_fee_cents), 0) AS hold_fees_cents"
        " FROM reservations rh WHERE rh.starts_at >= ? AND rh.starts_at < ?"
        " GROUP BY start_hour", profile_window).fetchall()}
    total_bookings = sum(as_int(r, "bookings") for r in hour_grouped.values())
    hour_rows: list[Record] = []
    for hour in list(range(24)):
        cell = hour_grouped.get(hour, {"bookings": 0, "cancelled": 0, "no_show": 0,
                                  "held_minutes": 0, "hold_fees_cents": 0})
        hour_rows.append({
            "hour": hour, "bookings": as_int(cell, "bookings"),
            "cancelled": as_int(cell, "cancelled"), "no_show": as_int(cell, "no_show"),
            "held_minutes": as_int(cell, "held_minutes"), "traded": as_int(cell, "bookings") > 0,
            "booking_share_permille": permille_of(
                as_int(cell, "bookings"), total_bookings),
            "hold_fees_cents": as_int(cell, "hold_fees_cents")})
    peak = max(hour_rows, key=lambda r: (as_int(r, "bookings"),
                                         -as_int(r, "hour")))
    return {
        "period": period_pair(profile_start, profile_end), "hours": hour_rows,
        "bookings": total_bookings, "hour_count": len(hour_rows),
        "held_minutes": sum(as_int(r, "held_minutes") for r in hour_rows),
        "peak_hour": as_int(peak, "hour") if total_bookings else None,
        "peak_bookings": as_int(peak, "bookings"),
    }


def hold_fee_profile(conn: sqlite3.Connection, hold_start: date,
                     hold_end: date) -> Record:
    """Hold fees by booking outcome, every status named.

    Fees on completed bookings are revenue for certainty; fees on
    no-shows are compensation; fees on cancellations are the
    number that argues about the cancellation policy. One total
    would hide which argument the money is making.
    """
    hold_bounds = period_bounds(hold_start, hold_end)
    hold_source = conn.execute(
        "SELECT hb.status AS status, COUNT(*) AS bookings,"
        " COALESCE(SUM(hb.hold_fee_cents), 0) AS hold_fees_cents,"
        " COALESCE(SUM(CAST(ROUND((julianday(hb.ends_at)"
        " - julianday(hb.starts_at)) * 1440) AS INTEGER)), 0) AS held_minutes,"
        " COUNT(DISTINCT hb.customer_id) AS customers,"
        " COUNT(DISTINCT hb.connector_id) AS connectors"
        " FROM reservations hb WHERE hb.starts_at >= ? AND hb.starts_at < ?"
        " GROUP BY hb.status", hold_bounds).fetchall()
    hold_found = {str(r["status"]): r for r in hold_source}
    hold_fee_total = sum(int(r["hold_fees_cents"]) for r in hold_source)
    hold_rows: list[Record] = []
    hold_labels = ("booked", "checked_in", "completed", "cancelled", "no_show", "expired")
    for hold_label in hold_labels:
        hold_row = hold_found.get(hold_label)
        if hold_row is None:
            hold_rows.append({
                "status": hold_label, "bookings": 0, "hold_fees_cents": 0,
                "held_minutes": 0, "customers": 0, "connectors": 0,
                "fee_share_permille": 0, "average_fee_milli_cents": 0})
        else:
            hold_entry = typed_row(
                hold_row, ints=("bookings", "hold_fees_cents", "held_minutes",
                                "customers", "connectors"), strs=("status",))
            hold_bookings = as_int(hold_entry, "bookings")
            hold_fees = as_int(hold_entry, "hold_fees_cents")
            hold_entry["fee_share_permille"] = permille_of(hold_fees, hold_fee_total)
            hold_entry["average_fee_milli_cents"] = average_milli(
                hold_fees, hold_bookings)
            hold_rows.append(hold_entry)
    return {
        "period": period_pair(hold_start, hold_end), "statuses": hold_rows,
        "bookings": sum(as_int(r, "bookings") for r in hold_rows),
        "hold_fees_cents": hold_fee_total,
    }


def weekday_profile(conn: sqlite3.Connection, rday_start: date,
                    rday_end: date) -> Record:
    """Bookings by start weekday with outcome weight per day.

    Weekend demand that mostly no-shows is a different problem
    from weekday demand that completes; outcomes ride beside the
    booking count so the shape is readable in one pass.
    """
    rday_bounds = period_bounds(rday_start, rday_end)
    rday_source = conn.execute(
        "SELECT CAST(strftime('%w', rwb.starts_at) AS INTEGER) AS weekday, COUNT(*) AS bookings,"
        " COALESCE(SUM(rwb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rwb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rwb.status = 'no_show'), 0) AS no_shows,"
        " COALESCE(SUM(rwb.hold_fee_cents), 0) AS hold_fees_cents,"
        " COALESCE(SUM(CAST(ROUND((julianday(rwb.ends_at)"
        " - julianday(rwb.starts_at)) * 1440) AS INTEGER)), 0) AS held_minutes"
        " FROM reservations rwb WHERE rwb.starts_at >= ? AND rwb.starts_at < ?"
        " GROUP BY weekday", rday_bounds).fetchall()
    rday_found = {int(r["weekday"]): r for r in rday_source}
    rday_total = sum(int(r["bookings"]) for r in rday_source)
    rday_rows: list[Record] = []
    for rday_number, rday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"), (6, "saturday"),
                                    (0, "sunday")):
        rday_row = rday_found.get(rday_number)
        if rday_row is None:
            rday_rows.append({
                "weekday": rday_label, "bookings": 0, "completed": 0,
                "cancelled": 0, "no_shows": 0, "hold_fees_cents": 0,
                "held_minutes": 0, "share_permille": 0, "completion_permille": 0})
        else:
            rday_entry = typed_row(
                rday_row, ints=("bookings", "completed", "cancelled", "no_shows",
                                "hold_fees_cents", "held_minutes"))
            rday_bookings = as_int(rday_entry, "bookings")
            rday_entry["weekday"] = rday_label
            rday_entry["share_permille"] = permille_of(rday_bookings, rday_total)
            rday_entry["completion_permille"] = permille_of(
                as_int(rday_entry, "completed"), rday_bookings)
            rday_rows.append(rday_entry)
    rday_busiest = max(rday_rows, key=lambda r: as_int(r, "bookings"))
    return {
        "period": period_pair(rday_start, rday_end), "weekdays": rday_rows,
        "bookings": rday_total, "busiest_weekday": rday_busiest["weekday"],
        "weekend_bookings": as_int(rday_rows[5], "bookings")
        + as_int(rday_rows[6], "bookings"),
    }
