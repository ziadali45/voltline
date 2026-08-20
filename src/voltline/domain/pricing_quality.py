"""Pricing quality read models: minimum charge, band overlaps, elasticity."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.domain.pricing import price_for, select_band_from, tariff_bands
from voltline.errors import ValidationError
from voltline.money import average_milli, bps_of, energy_charge_cents, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds

_WEEKDAY_NAMES = tuple(name.lower() for name in calendar.day_name)


def _tariff_summary(tariff: Record) -> Record:
    return {
        "tariff_id": tariff["id"],
        "tariff_name": tariff["name"],
        "currency": tariff["currency"],
    }


def minimum_charge_impact(
    conn: sqlite3.Connection, tariff_id: int, impact_start: date, impact_end: date
) -> Record:
    """How often the tariff minimum lifted a completed session's price.

    Each session is repriced with the band rate it faced; uplift is
    the pre-tax gap between the minimum and the energy+fee+idle
    subtotal. Stored amounts are compared, never rewritten.
    """
    minimum_tariff = load(conn, "tariff", tariff_id)
    minimum_bands = tariff_bands(conn, tariff_id)
    minimum_cents = as_int(minimum_tariff, "min_charge_cents")
    bounds = period_bounds(impact_start, impact_end)
    rows = conn.execute(
        "SELECT billed.id AS session_id, billed.started_at AS started_at,"
        " billed.energy_mwh AS energy_mwh, billed.idle_minutes AS idle_minutes,"
        " billed.amount_cents AS amount_cents, billed.tax_cents AS tax_cents"
        " FROM sessions billed WHERE billed.tariff_id = ?"
        " AND billed.status = 'completed' AND billed.ended_at >= ?"
        " AND billed.ended_at < ? ORDER BY billed.id",
        (tariff_id, *bounds),
    ).fetchall()
    affected: list[Record] = []
    stored_total = 0
    no_minimum_total = 0
    for impact_row in rows:
        rate, label = select_band_from(
            minimum_tariff, minimum_bands, parse_ts(str(impact_row["started_at"]))
        )
        priced = price_for(
            minimum_tariff,
            rate,
            label,
            energy_mwh=int(impact_row["energy_mwh"]),
            idle_minutes=int(impact_row["idle_minutes"]),
        )
        subtotal_before_minimum = priced.energy_cents + priced.session_fee_cents + priced.idle_cents
        uplift = max(0, minimum_cents - subtotal_before_minimum)
        stored_total += int(impact_row["amount_cents"])
        no_minimum_total += subtotal_before_minimum + bps_of(
            subtotal_before_minimum, as_int(minimum_tariff, "tax_bps")
        )
        if uplift:
            affected.append(
                {
                    "session_id": impact_row["session_id"],
                    "energy_mwh": impact_row["energy_mwh"],
                    "band_label": label,
                    "subtotal_before_minimum_cents": subtotal_before_minimum,
                    "uplift_cents": uplift,
                    "amount_cents": impact_row["amount_cents"],
                }
            )
    affected.sort(key=lambda entry: (-as_int(entry, "uplift_cents"), as_int(entry, "session_id")))
    uplift_total = sum(as_int(entry, "uplift_cents") for entry in affected)
    return {
        **_tariff_summary(minimum_tariff),
        "min_charge_cents": minimum_cents,
        "period": period_pair(impact_start, impact_end),
        "sessions": len(rows),
        "affected_sessions": len(affected),
        "affected_permille": (round_ratio(len(affected) * 1000, len(rows)) if rows else 0),
        "uplift_cents": uplift_total,
        "average_uplift_milli_cents": (
            average_milli(uplift_total, len(affected)) if affected else 0
        ),
        "stored_revenue_cents": stored_total,
        "revenue_without_minimum_cents": no_minimum_total,
        "revenue_delta_cents": stored_total - no_minimum_total,
        "affected": affected[:10],
    }


def _repair_intervals(band: Record) -> list[tuple[int, int, int]]:
    """(weekday, start, end) minute intervals; wraps split at midnight."""
    start = as_int(band, "start_minute")
    end = as_int(band, "end_minute")
    band_mask = as_int(band, "days_mask")
    intervals: list[tuple[int, int, int]] = []
    for weekday in range(7):
        if not band_mask & (1 << weekday):
            continue  # band inactive that weekday
        if start == end:
            intervals.append((weekday, 0, 1440))
        elif start < end:
            intervals.append((weekday, start, end))
        else:
            intervals.append((weekday, start, 1440))
            intervals.append(((weekday + 1) % 7, 0, end))
    return intervals


def band_overlap_repair(conn: sqlite3.Connection, tariff_id: int, limit: int = 20) -> Record:
    """Overlapping bands with a concrete, conservative repair per pair.

    Overlapping bands make pricing raise, so each overlap names the
    weekday, minutes and both bands. The suggestion keeps the
    earlier-starting band and trims the later band's start to the
    earlier band's end on that weekday; wrapping bands are flagged
    for manual review instead of a guessed edit.
    """
    validate_limit(limit, maximum=75)
    overlap_tariff = load(conn, "tariff", tariff_id)
    bands = [
        dict(row)
        for row in conn.execute(
            "SELECT id, label, start_minute, end_minute, days_mask,"
            " rate_cents_per_kwh FROM tariff_bands WHERE tariff_id = ?"
            " ORDER BY start_minute, id",
            (tariff_id,),
        ).fetchall()
    ]
    overlap_rows: list[Record] = []
    for first_index, first in enumerate(bands):
        for second in bands[first_index + 1 :]:
            for weekday, first_start, first_end in _repair_intervals(first):
                for other_day, second_start, second_end in _repair_intervals(second):
                    if weekday != other_day:
                        continue  # intervals on different weekdays
                    overlap_start = max(first_start, second_start)
                    overlap_end = min(first_end, second_end)
                    if overlap_start >= overlap_end:
                        continue  # intervals merely touch or miss
                    wraps = as_int(first, "start_minute") > as_int(first, "end_minute") or as_int(
                        second, "start_minute"
                    ) > as_int(second, "end_minute")
                    if first_start <= second_start:
                        earlier, later = first, second
                        earlier_end, later_end = first_end, second_end
                    else:
                        earlier, later = second, first
                        earlier_end, later_end = second_end, first_end
                    contained = (
                        f"remove {later['label']} on "
                        f"{_WEEKDAY_NAMES[weekday]} "
                        f"(contained in {earlier['label']})"
                    )
                    trim = (
                        f"trim {later['label']} start to minute "
                        f"{earlier_end} on {_WEEKDAY_NAMES[weekday]}"
                    )
                    suggestion = (
                        "manual_review_wrapping_band"
                        if wraps
                        else contained
                        if earlier_end >= later_end
                        else trim
                    )
                    overlap_rows.append(
                        {
                            "weekday": _WEEKDAY_NAMES[weekday],
                            "overlap_start_minute": overlap_start,
                            "overlap_end_minute": overlap_end,
                            "overlap_minutes": overlap_end - overlap_start,
                            "first_band": first["label"],
                            "second_band": second["label"],
                            "first_rate_cents_per_kwh": first["rate_cents_per_kwh"],
                            "second_rate_cents_per_kwh": second["rate_cents_per_kwh"],
                            "suggestion": suggestion,
                        }
                    )
    overlap_rows.sort(
        key=lambda entry: (
            _WEEKDAY_NAMES.index(str(entry["weekday"])),
            as_int(entry, "overlap_start_minute"),
            str(entry["first_band"]),
        )
    )
    return {
        **_tariff_summary(overlap_tariff),
        "bands": len(bands),
        "overlap_count": len(overlap_rows),
        "overlap_minutes": sum(as_int(entry, "overlap_minutes") for entry in overlap_rows),
        "overlaps": overlap_rows[:limit],
        "limit": limit,
        "truncated": len(overlap_rows) > limit,
        "pricing_safe": not overlap_rows,
    }


def elasticity_simulation(
    conn: sqlite3.Connection,
    tariff_id: int,
    scenario_start: date,
    scenario_end: date,
    *,
    rate_delta_bps: int = 1000,
    elasticity_bps: int = 5000,
) -> Record:
    """Price-change scenario: demand scales by stated elasticity.

    Demand factor is 1 - elasticity * rate change, in exact bps.
    Projected revenue reprices projected energy at the new base rate
    plus session fees on projected sessions and tax; band mix and
    idle are not modelled and the basis says so. This is a scenario
    calculator, not a forecast.
    """
    if rate_delta_bps not in range(-5000, 10001):
        raise ValidationError("rate delta must be -5000 to 10000 bps", code="bad_rate_delta")
    if elasticity_bps not in range(30001):
        raise ValidationError("elasticity must be 0 to 30000 bps", code="bad_elasticity")
    demand_factor_bps = 10000 - round_ratio(elasticity_bps * rate_delta_bps, 10000)
    if demand_factor_bps <= 0:
        raise ValidationError("elasticity and rate delta would erase demand", code="demand_erased")
    elasticity_tariff = load(conn, "tariff", tariff_id)
    elasticity_base_rate = as_int(elasticity_tariff, "energy_rate_cents_per_kwh")
    new_rate = round_ratio(elasticity_base_rate * (10000 + rate_delta_bps), 10000)
    bounds = period_bounds(scenario_start, scenario_end)
    row = conn.execute(
        "SELECT COUNT(*) AS scenario_sessions,"
        " COALESCE(SUM(scenario.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(scenario.amount_cents), 0) AS revenue_cents"
        " FROM sessions scenario WHERE scenario.tariff_id = ?"
        " AND scenario.status = 'completed' AND scenario.ended_at >= ?"
        " AND scenario.ended_at < ?",
        (tariff_id, *bounds),
    ).fetchone()
    elasticity_sessions = int(row["scenario_sessions"])
    energy = int(row["energy_mwh"])
    stored_revenue = int(row["revenue_cents"])
    projected_sessions_milli = round_ratio(elasticity_sessions * demand_factor_bps, 10)
    projected_energy = round_ratio(energy * demand_factor_bps, 10000)
    energy_revenue = energy_charge_cents(projected_energy, new_rate)
    fee_revenue = round_ratio(
        projected_sessions_milli * as_int(elasticity_tariff, "session_fee_cents"), 1000
    )
    subtotal = energy_revenue + fee_revenue
    projected_revenue = subtotal + bps_of(subtotal, as_int(elasticity_tariff, "tax_bps"))
    return {
        **_tariff_summary(elasticity_tariff),
        "period": period_pair(scenario_start, scenario_end),
        "rate_delta_bps": rate_delta_bps,
        "elasticity_bps": elasticity_bps,
        "base_rate_cents_per_kwh": elasticity_base_rate,
        "new_rate_cents_per_kwh": new_rate,
        "demand_factor_bps": demand_factor_bps,
        "sessions": elasticity_sessions,
        "energy_mwh": energy,
        "stored_revenue_cents": stored_revenue,
        "projected_sessions_milli": projected_sessions_milli,
        "projected_energy_mwh": projected_energy,
        "projected_energy_revenue_cents": energy_revenue,
        "projected_fee_revenue_cents": fee_revenue,
        "projected_revenue_cents": projected_revenue,
        "revenue_delta_cents": projected_revenue - stored_revenue,
        "basis": "base rate only; band mix and idle not modelled",
    }
