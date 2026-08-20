"""Reservation quality: no-show risk, booking cadence, hold-fee refunds."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from itertools import pairwise

from voltline.domain.common import as_int, bump, count_by, load, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds


def no_show_risk(
    conn: sqlite3.Connection, moment: datetime, horizon_hours: int = 48, limit: int = 20
) -> Record:
    """Upcoming bookings risk_scored for no-show risk, riskiest first.

    Points are stated, not learned: 25 per past no-show (capped at
    50), 15 with no hold fee, 15 for a booking of four hours or
    more, 10 starting within two hours, 10 after two cancellations.
    """
    if horizon_hours not in range(1, 337):
        raise ValidationError("risk horizon must be 1 to 336 hours", code="bad_horizon")
    validate_limit(limit, maximum=173)
    horizon_end = moment + timedelta(hours=horizon_hours)
    risk_rows = conn.execute(
        "SELECT booking.id AS reservation_id, booking.starts_at AS starts_at,"
        " booking.ends_at AS ends_at, booking.hold_fee_cents AS hold_fee_cents,"
        " booking.customer_id AS customer_id, driver.name AS customer_name,"
        " plug.label AS connector_label, depot.code AS site_code,"
        " (SELECT COUNT(*) FROM reservations hist WHERE hist.customer_id"
        "   = booking.customer_id AND hist.status = 'no_show') AS past_no_shows,"
        " (SELECT COUNT(*) FROM reservations done WHERE done.customer_id"
        "   = booking.customer_id AND done.status = 'completed') AS past_completed,"
        " (SELECT COUNT(*) FROM reservations gone WHERE gone.customer_id"
        "   = booking.customer_id AND gone.status = 'cancelled') AS past_cancelled"
        " FROM reservations booking JOIN customers driver"
        " ON driver.id = booking.customer_id"
        " JOIN connectors plug ON plug.id = booking.connector_id"
        " JOIN charge_points unit ON unit.id = plug.charge_point_id JOIN sites depot"
        " ON depot.id = unit.site_id"
        " WHERE booking.status = 'booked' AND booking.starts_at >= ?"
        " AND booking.starts_at < ? ORDER BY booking.starts_at, booking.id",
        (format_ts(moment), format_ts(horizon_end)),
    ).fetchall()
    risk_scored: list[Record] = []
    for risk_row in risk_rows:
        risk_starts = parse_ts(str(risk_row["starts_at"]))
        risk_ends = parse_ts(str(risk_row["ends_at"]))
        risk_duration = int((risk_ends - risk_starts).total_seconds() // 60)
        risk_factors: list[str] = []
        risk_points = min(50, int(risk_row["past_no_shows"]) * 25)

        def flag(points: int, factor: str, factors: list[str] = risk_factors) -> None:
            nonlocal risk_points
            risk_points += points
            factors.append(factor)

        if risk_row["past_no_shows"]:
            risk_factors.append("past_no_shows")
        if not risk_row["hold_fee_cents"]:
            flag(15, "no_hold_fee")
        if risk_duration >= 240:
            flag(15, "long_booking")
        if risk_starts - moment <= timedelta(hours=2):
            flag(10, "starts_soon")
        if int(risk_row["past_cancelled"]) >= 2:
            flag(10, "repeat_cancellations")
        risk_tier_value = "high" if risk_points >= 50 else "medium" if risk_points >= 25 else "low"
        risk_scored.append(
            {
                "reservation_id": risk_row["reservation_id"],
                "customer_id": risk_row["customer_id"],
                "customer_name": risk_row["customer_name"],
                "connector_label": risk_row["connector_label"],
                "site_code": risk_row["site_code"],
                "starts_at": risk_row["starts_at"],
                "ends_at": risk_row["ends_at"],
                "duration_minutes": risk_duration,
                "hold_fee_cents": risk_row["hold_fee_cents"],
                "past_no_shows": risk_row["past_no_shows"],
                "past_completed": risk_row["past_completed"],
                "past_cancelled": risk_row["past_cancelled"],
                "risk_score": risk_points,
                "risk_tier": risk_tier_value,
                "factors": risk_factors,
            }
        )
    risk_scored.sort(
        key=lambda risk_entry: (
            -as_int(risk_entry, "risk_score"),
            str(risk_entry["starts_at"]),
            as_int(risk_entry, "reservation_id"),
        )
    )
    return {
        "at": format_ts(moment),
        "horizon_hours": horizon_hours,
        "basis": "stated points",
        "horizon_end": format_ts(horizon_end),
        "upcoming_bookings": len(risk_scored),
        "tier_counts": count_by((e["risk_tier"] for e in risk_scored), ("high", "medium", "low")),
        "bookings": risk_scored[:limit],
        "limit": limit,
        "truncated": len(risk_scored) > limit,
    }


def booking_cadence(
    conn: sqlite3.Connection, cadence_start: date, cadence_end: date, limit: int = 20
) -> Record:
    """Per-customer booking rhythm for reservations starting in period.

    Cadence is the mean gap between a customer's booking booking_start in
    milli-days; single-booking customers report zero rather than a
    fabricated interval. Outcome counts ride alongside.
    """
    validate_limit(limit, maximum=127)
    bounds = period_bounds(cadence_start, cadence_end)
    cadence_rows = conn.execute(
        "SELECT booking.customer_id AS customer_id, booker.name AS customer_name,"
        " booking.connector_id AS connector_id, booking.status AS status,"
        " booking.starts_at AS starts_at, booking.ends_at AS ends_at,"
        " booking.hold_fee_cents AS hold_fee_cents"
        " FROM reservations booking JOIN customers booker"
        " ON booker.id = booking.customer_id"
        " WHERE booking.starts_at >= ? AND booking.starts_at < ?"
        " ORDER BY booking.customer_id, booking.starts_at, booking.id",
        bounds,
    ).fetchall()
    customers: dict[int, Record] = {}
    starts_by_customer: dict[int, list[datetime]] = {}
    plugs_by_customer: dict[int, set[int]] = {}
    for cadence_row in cadence_rows:
        customer_id = int(cadence_row["customer_id"])
        cadence_entry = customers.setdefault(
            customer_id,
            {
                "customer_id": customer_id,
                "customer_name": cadence_row["customer_name"],
                "bookings": 0,
                "completed": 0,
                "no_show": 0,
                "cancelled": 0,
                "expired": 0,
                "booked": 0,
                "checked_in": 0,
                "duration_minutes": 0,
                "hold_fee_cents": 0,
                "first_start": cadence_row["starts_at"],
                "last_start": cadence_row["starts_at"],
            },
        )
        bump(cadence_entry, "bookings")
        status = str(cadence_row["status"])
        if status in ("completed", "no_show", "cancelled", "expired", "booked", "checked_in"):
            cadence_entry[status] = as_int(cadence_entry, status) + 1
        booking_start = parse_ts(str(cadence_row["starts_at"]))
        booking_end = parse_ts(str(cadence_row["ends_at"]))
        cadence_entry["duration_minutes"] = as_int(cadence_entry, "duration_minutes") + int(
            (booking_end - booking_start).total_seconds() // 60
        )
        bump(cadence_entry, "hold_fee_cents", int(cadence_row["hold_fee_cents"]))
        plugs_by_customer.setdefault(customer_id, set()).add(int(cadence_row["connector_id"]))
        cadence_entry["last_start"] = cadence_row["starts_at"]
        starts_by_customer.setdefault(customer_id, []).append(booking_start)
    cadence_ordered: list[Record] = []
    for customer_id, cadence_entry in customers.items():
        booking_starts = starts_by_customer[customer_id]
        gaps_milli_days = [
            int((later - earlier).total_seconds() * 1000 // 86400)
            for earlier, later in pairwise(booking_starts)
        ]
        cadence_bookings = as_int(cadence_entry, "bookings")
        cadence_ordered.append(
            {
                "customer_id": customer_id,
                "customer_name": cadence_entry["customer_name"],
                "bookings": cadence_bookings,
                "completed": cadence_entry["completed"],
                "no_show": cadence_entry["no_show"],
                "cancelled": cadence_entry["cancelled"],
                "expired": cadence_entry["expired"],
                "booked": cadence_entry["booked"],
                "checked_in": cadence_entry["checked_in"],
                "distinct_connectors": len(plugs_by_customer[customer_id]),
                "duration_minutes": cadence_entry["duration_minutes"],
                "average_duration_milli_minutes": average_milli(
                    as_int(cadence_entry, "duration_minutes"), cadence_bookings
                ),
                "hold_fee_cents": cadence_entry["hold_fee_cents"],
                "first_start": cadence_entry["first_start"],
                "last_start": cadence_entry["last_start"],
                "mean_gap_milli_days": (
                    round_ratio(sum(gaps_milli_days), len(gaps_milli_days))
                    if gaps_milli_days
                    else 0
                ),
                "no_show_permille": round_ratio(
                    as_int(cadence_entry, "no_show") * 1000, cadence_bookings
                ),
            }
        )
    cadence_ordered.sort(
        key=lambda cadence_entry: (
            -as_int(cadence_entry, "bookings"),
            as_int(cadence_entry, "customer_id"),
        )
    )
    return {
        "period": period_pair(cadence_start, cadence_end),
        "customers": cadence_ordered[:limit],
        "customer_count": len(cadence_ordered),
        "bookings": len(cadence_rows),
        "limit": limit,
        "truncated": len(cadence_ordered) > limit,
    }


def hold_fee_refund_preview(
    conn: sqlite3.Connection, reservation_id: int, moment: datetime
) -> Record:
    """What cancelling now would refund_value from the hold preview_fee.

    Stated policy: full refund_value at least 24 hours before start, half
    from 4 to 24 hours, none inside 4 hours or after start. Only a
    booked reservation can be cancelled; other states preview as
    not refundable with the preview_reason named. Nothing is written.
    """
    preview_booking = load(conn, "reservation", reservation_id)
    preview_starts = parse_ts(str(preview_booking["starts_at"]))
    preview_fee = as_int(preview_booking, "hold_fee_cents")
    minutes_until_start = int((preview_starts - moment).total_seconds() // 60)
    if preview_booking["status"] != "booked":
        refund_permille, preview_verdict = 0, "not_refundable"
        preview_reason = f"reservation is {preview_booking['status']}, not booked"
    elif minutes_until_start >= 24 * 60:
        refund_permille = 1000
        preview_verdict = "full_refund"
        preview_reason = "at least 24 hours before start"
    elif minutes_until_start >= 4 * 60:
        refund_permille = 500
        preview_verdict = "half_refund"
        preview_reason = "between 4 and 24 hours before start"
    else:
        refund_permille, preview_verdict = 0, "no_refund"
        preview_reason = "inside 4 hours of start or already started"
    refund_value = round_ratio(preview_fee * refund_permille, 1000)
    return {
        "reservation_id": reservation_id,
        "status": preview_booking["status"],
        "starts_at": preview_booking["starts_at"],
        "ends_at": preview_booking["ends_at"],
        "at": format_ts(moment),
        "minutes_until_start": minutes_until_start,
        "hold_fee_cents": preview_fee,
        "refund_permille": refund_permille,
        "refund_cents": refund_value,
        "retained_cents": preview_fee - refund_value,
        "verdict": preview_verdict,
        "reason": preview_reason,
        "policy": "full >=24h, half 4-24h, none <4h; booked only",
    }
