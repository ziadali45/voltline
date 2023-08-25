"""Reservation quality: no-show risk, booking cadence, hold-fee refunds."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from itertools import pairwise

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds


def no_show_risk(conn: sqlite3.Connection, moment: datetime,
                 horizon_hours: int = 48, limit: int = 20) -> Record:
    """Upcoming bookings risk_scored for no-show risk, riskiest first.

    Points are stated, not learned: 25 per past no-show (capped at
    50), 15 with no hold fee, 15 for a booking of four hours or
    more, 10 starting within two hours, 10 after two cancellations.
    """
    if horizon_hours not in range(1, 337):
        raise ValidationError(
            "risk horizon must be 1 to 336 hours", code="bad_horizon")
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
        (format_ts(moment), format_ts(horizon_end))).fetchall()
    risk_scored: list[Record] = []
    for risk_row in risk_rows:
        risk_starts = parse_ts(str(risk_row["starts_at"]))
        risk_ends = parse_ts(str(risk_row["ends_at"]))
        risk_duration = int((risk_ends - risk_starts).total_seconds() // 60)
        risk_factors: list[str] = []
        risk_points = min(50, int(risk_row["past_no_shows"]) * 25)

        def flag(points: int, factor: str,
                 factors: list[str] = risk_factors) -> None:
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
        risk_scored.append({
            "reservation_id": risk_row["reservation_id"],
            "customer_id": risk_row["customer_id"],
            "customer_name": risk_row["customer_name"],
            "connector_label": risk_row["connector_label"],
            "site_code": risk_row["site_code"], "starts_at": risk_row["starts_at"],
            "ends_at": risk_row["ends_at"], "duration_minutes": risk_duration,
            "hold_fee_cents": risk_row["hold_fee_cents"],
            "past_no_shows": risk_row["past_no_shows"],
            "past_completed": risk_row["past_completed"],
            "past_cancelled": risk_row["past_cancelled"],
            "risk_score": risk_points, "risk_tier": risk_tier_value, "factors": risk_factors})
    risk_scored.sort(key=lambda risk_entry: (-as_int(risk_entry, "risk_score"),
                                   str(risk_entry["starts_at"]),
                                   as_int(risk_entry, "reservation_id")))
    return {
        "at": format_ts(moment), "horizon_hours": horizon_hours, "basis": "stated points",
        "horizon_end": format_ts(horizon_end),
        "upcoming_bookings": len(risk_scored),
        "tier_counts": {t: sum(1 for e in risk_scored if e["risk_tier"] == t)
                        for t in ("high", "medium", "low")},
        "bookings": risk_scored[:limit], "limit": limit, "truncated": len(risk_scored) > limit,
    }
