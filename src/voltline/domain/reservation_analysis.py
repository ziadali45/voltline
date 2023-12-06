"""Reservation analysis: duration bands, density, booking value.

Read models over reservation windows and outcomes. Held minutes are
whole minutes between start and end computed in SQL; cancelled and
expired bookings are counted where they say something about demand
and excluded where they would inflate utilisation.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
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
        " CAST(ROUND((julianday(ends_at) - julianday(starts_at)) * 1440)"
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
        **common.totals_of(duration_rows, ("held_minutes", "hold_fees_cents")),
    }


def connector_density(conn: sqlite3.Connection, density_start: date,
                      density_end: date, *, limit: int = 20) -> Record:
    """Booking pressure per connector: held minutes and no-shows.

    Every connector appears, including never-booked plugs, because
    zero density against installed capacity is the expansion signal.
    Held minutes exclude cancelled bookings, which released the plug.
    """
    common.validate_limit(limit, maximum=239)
    density_window = period_bounds(density_start, density_end)
    density_source = conn.execute(
        "SELECT dp.id AS connector_id, dp.label AS label,"
        " dp.standard AS standard, dpoint.serial AS charge_point_serial,"
        " dsite.code AS site_code, COUNT(dr.id) AS bookings,"
        " COALESCE(SUM(dr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(dr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(dr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(CASE WHEN dr.status = 'cancelled' THEN 0 ELSE"
        " CAST(ROUND((julianday(dr.ends_at) - julianday(dr.starts_at)) * 1440)"
        " AS INTEGER) END), 0) AS held_minutes,"
        " COALESCE(SUM(dr.hold_fee_cents), 0) AS hold_fees_cents"
        " FROM connectors dp"
        " JOIN charge_points dpoint ON dpoint.id = dp.charge_point_id"
        " JOIN sites dsite ON dsite.id = dpoint.site_id"
        " LEFT JOIN reservations dr ON dr.connector_id = dp.id"
        " AND dr.starts_at >= ? AND dr.starts_at < ?"
        " GROUP BY dp.id, dp.label, dp.standard, dpoint.serial, dsite.code"
        " ORDER BY held_minutes DESC, dp.id", density_window).fetchall()
    period_days = (density_end - density_start).days + 1
    density_rows: list[Record] = []
    for row in density_source[:limit]:
        entry = typed_row(
            row, ints=("connector_id", "bookings", "completed", "no_show",
                       "cancelled", "held_minutes", "hold_fees_cents"),
            strs=("label", "standard", "charge_point_serial", "site_code"))
        entry["held_share_of_period_permille"] = permille_of(
            as_int(entry, "held_minutes"), period_days * 1440)
        entry["no_show_permille"] = permille_of(
            as_int(entry, "no_show"), as_int(entry, "bookings"))
        density_rows.append(entry)
    return {
        "period": period_pair(density_start, density_end),
        "period_days": period_days, "connectors": density_rows,
        "connector_total": len(density_source), "truncated": len(density_source) > limit,
        **common.totals_of(density_rows, ("held_minutes", "bookings")),
    }


def customer_booking_value(conn: sqlite3.Connection, value_start: date,
                           value_end: date, *, limit: int = 20) -> Record:
    """Booking behaviour per customer: outcomes, fees, linked charging.

    A booking counts as converted when it carries a session id, which
    is stricter than completed status and catches check-ins that
    never actually charged.
    """
    common.validate_limit(limit, maximum=241)
    value_window = period_bounds(value_start, value_end)
    value_source = conn.execute(
        "SELECT vc.id AS customer_id, vc.name AS customer_name,"
        " vc.status AS customer_status, COUNT(vr.id) AS bookings,"
        " COALESCE(SUM(vr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(vr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(vr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(vr.session_id IS NOT NULL), 0) AS converted,"
        " COALESCE(SUM(vr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COALESCE(SUM(CAST(ROUND((julianday(vr.ends_at)"
        " - julianday(vr.starts_at)) * 1440) AS INTEGER)), 0) AS held_minutes"
        " FROM customers vc"
        " JOIN reservations vr ON vr.customer_id = vc.id"
        " AND vr.starts_at >= ? AND vr.starts_at < ?"
        " GROUP BY vc.id, vc.name, vc.status"
        " ORDER BY bookings DESC, vc.id", value_window).fetchall()
    value_rows: list[Record] = []
    for row in value_source[:limit]:
        entry = typed_row(
            row, ints=("customer_id", "bookings", "completed", "no_show",
                       "cancelled", "converted", "hold_fees_cents",
                       "held_minutes"),
            strs=("customer_name", "customer_status"))
        entry["conversion_permille"] = permille_of(
            as_int(entry, "converted"), as_int(entry, "bookings"))
        entry["no_show_permille"] = permille_of(as_int(entry, "no_show"),
                                               as_int(entry, "bookings"))
        entry["average_held_milli_minutes"] = average_milli(
            as_int(entry, "held_minutes"), as_int(entry, "bookings"))
        value_rows.append(entry)
    return {
        "period": period_pair(value_start, value_end),
        "customers": value_rows, "customer_total": len(value_source),
        "truncated": len(value_source) > limit,
        **common.totals_of(value_rows, ("bookings", "converted", "hold_fees_cents")),
    }


def status_funnel(conn: sqlite3.Connection, funnel_start: date, funnel_end: date) -> Record:
    """Reservation outcomes as a funnel over final statuses.

    Final status is all history keeps, so conversion here means the
    share of period bookings that ended completed, checked in or
    no-show; still-booked rows are named so a young period does not
    read as mass cancellation.
    """
    funnel_window = period_bounds(funnel_start, funnel_end)
    rows = conn.execute(
        "SELECT fr.status AS status, COUNT(*) AS bookings,"
        " COALESCE(SUM(fr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COALESCE(SUM(fr.session_id IS NOT NULL), 0) AS converted,"
        " COALESCE(SUM(CAST(ROUND((julianday(fr.ends_at) - julianday(fr.starts_at))"
        " * 1440) AS INTEGER)), 0) AS held_minutes"
        " FROM reservations fr WHERE fr.starts_at >= ? AND fr.starts_at < ?"
        " GROUP BY fr.status", funnel_window).fetchall()
    found = {str(row["status"]): dict(row) for row in rows}
    total_bookings = sum(as_int(row, "bookings") for row in found.values())
    funnel_rows: list[Record] = []
    for label in ("booked", "checked_in", "completed", "cancelled",
                  "no_show", "expired"):
        cell = found.get(label, {"bookings": 0, "hold_fees_cents": 0,
                                 "converted": 0, "held_minutes": 0})
        funnel_rows.append({
            "status": label, "bookings": as_int(cell, "bookings"),
            "hold_fees_cents": as_int(cell, "hold_fees_cents"),
            "decided": label not in ("booked", "checked_in"),
            "converted": as_int(cell, "converted"), "held_minutes": as_int(cell, "held_minutes"),
            "share_permille": permille_of(as_int(cell, "bookings"),
                                         total_bookings)})
    by_status = {str(r["status"]): as_int(r, "bookings") for r in funnel_rows}
    decided = total_bookings - by_status["booked"] - by_status["checked_in"]
    return {
        "period": period_pair(funnel_start, funnel_end), "statuses": funnel_rows,
        "bookings": total_bookings, "status_count": len(funnel_rows),
        "decided": decided,
        "completion_of_decided_permille": permille_of(
            by_status["completed"], decided),
        "no_show_of_decided_permille": permille_of(by_status["no_show"], decided),
        "hold_fees_cents": sum(as_int(r, "hold_fees_cents") for r in funnel_rows),
    }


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
