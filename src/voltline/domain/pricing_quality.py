"""Pricing quality read models: minimum charge, band overlaps, elasticity."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.domain.pricing import price_for, select_band
from voltline.errors import ValidationError
from voltline.money import average_milli, bps_of, energy_charge_cents, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds

_WEEKDAY_NAMES = tuple(name.lower() for name in calendar.day_name)


def _tariff_summary(tariff: Record) -> Record:
    return {"tariff_id": tariff["id"], "tariff_name": tariff["name"],
            "currency": tariff["currency"]}


def minimum_charge_impact(conn: sqlite3.Connection, tariff_id: int,
                          impact_start: date, impact_end: date) -> Record:
    """How often the tariff minimum lifted a completed session's price.

    Each session is repriced with the band rate it faced; uplift is
    the pre-tax gap between the minimum and the energy+fee+idle
    subtotal. Stored amounts are compared, never rewritten.
    """
    minimum_tariff = load(conn, "tariff", tariff_id)
    minimum_cents = as_int(minimum_tariff, "min_charge_cents")
    bounds = period_bounds(impact_start, impact_end)
    rows = conn.execute(
        "SELECT billed.id AS session_id, billed.started_at AS started_at,"
        " billed.energy_mwh AS energy_mwh, billed.idle_minutes AS idle_minutes,"
        " billed.amount_cents AS amount_cents, billed.tax_cents AS tax_cents"
        " FROM sessions billed WHERE billed.tariff_id = ?"
        " AND billed.status = 'completed' AND billed.ended_at >= ?"
        " AND billed.ended_at < ? ORDER BY billed.id",
        (tariff_id, *bounds)).fetchall()
    affected: list[Record] = []
    stored_total = 0
    no_minimum_total = 0
    for row in rows:
        rate, label = select_band(
            conn, tariff_id, parse_ts(str(row["started_at"])))
        priced = price_for(minimum_tariff, rate, label,
                           energy_mwh=int(row["energy_mwh"]), idle_minutes=int(row["idle_minutes"]))
        subtotal_before_minimum = (priced.energy_cents + priced.session_fee_cents
                                   + priced.idle_cents)
        uplift = max(0, minimum_cents - subtotal_before_minimum)
        stored_total += int(row["amount_cents"])
        no_minimum_total += (subtotal_before_minimum
                             + bps_of(subtotal_before_minimum,
                                      as_int(minimum_tariff, "tax_bps")))
        if uplift:
            affected.append({
                "session_id": row["session_id"], "energy_mwh": row["energy_mwh"],
                "band_label": label,
                "subtotal_before_minimum_cents": subtotal_before_minimum,
                "uplift_cents": uplift, "amount_cents": row["amount_cents"]})
    affected.sort(key=lambda entry: (-as_int(entry, "uplift_cents"), as_int(entry, "session_id")))
    uplift_total = sum(as_int(entry, "uplift_cents") for entry in affected)
    return {
        **_tariff_summary(minimum_tariff),
        "min_charge_cents": minimum_cents,
        "period": period_pair(impact_start, impact_end),
        "sessions": len(rows), "affected_sessions": len(affected),
        "affected_permille": (round_ratio(len(affected) * 1000, len(rows))
                              if rows else 0),
        "uplift_cents": uplift_total,
        "average_uplift_milli_cents": (average_milli(uplift_total, len(affected))
                                       if affected else 0),
        "stored_revenue_cents": stored_total,
        "revenue_without_minimum_cents": no_minimum_total,
        "revenue_delta_cents": stored_total - no_minimum_total,
        "affected": affected[:10],
    }
