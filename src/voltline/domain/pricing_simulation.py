"""Tariff simulation: break-even, band earnings, repricing periods.

Read-only what-if analysis over completed sessions, priced with the
same pure arithmetic as live quotes (see pricing.price_for) so a
simulation cannot drift from what drivers would actually be charged.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, load
from voltline.domain.pricing import price_for, select_band
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import now_utc, parse_ts, period_bounds


def break_even(
    conn: sqlite3.Connection, tariff_id: int, *, other_id: int,
    idle_minutes: int = 0, started_at: datetime | None = None,
    max_energy_mwh: int = 200_000_000,
) -> Record:
    """First whole-kWh energy where the cheaper of two tariffs flips.

    Scans exact quotes at 1 kWh steps with both tariffs loaded once.
    Fees and minimum charges dominate small charges while the energy
    rate dominates large ones, so the flip point is where a driver
    profile stops suiting one plan and starts suiting the other.
    ``flip_energy_mwh`` is null when one tariff wins throughout.
    """
    if tariff_id == other_id:
        raise ValidationError("break-even needs two different tariffs",
                              code="bad_tariff_ids")
    if not 1_000_000 <= max_energy_mwh <= 1_000_000_000:
        raise ValidationError("max energy must be 1..1000 kWh in mWh",
                              code="bad_energy")
    moment = started_at or now_utc()
    sides = []
    for candidate in (tariff_id, other_id):
        tariff = load(conn, "tariff", candidate)
        rate, label = select_band(conn, candidate, moment)
        sides.append((candidate, tariff, rate, label))

    def totals(energy: int) -> tuple[int, int]:
        first = price_for(sides[0][1], sides[0][2], sides[0][3],
                          energy_mwh=energy, idle_minutes=idle_minutes)
        second = price_for(sides[1][1], sides[1][2], sides[1][3],
                           energy_mwh=energy, idle_minutes=idle_minutes)
        return first.total_cents, second.total_cents

    def cheaper(pair: tuple[int, int]) -> int | None:
        if pair[0] == pair[1]:
            return None
        return tariff_id if pair[0] < pair[1] else other_id

    start_totals, flip = totals(0), None
    energy = 1_000_000
    while energy <= max_energy_mwh:
        if cheaper(totals(energy)) != cheaper(start_totals):
            flip = energy
            break
        energy += 1_000_000
    end_totals = totals(max_energy_mwh)
    return {
        "tariff_id": tariff_id, "other_id": other_id,
        "idle_minutes": idle_minutes, "max_energy_mwh": max_energy_mwh,
        "cheaper_at_zero": cheaper(start_totals),
        "totals_at_zero_cents": list(start_totals),
        "flip_energy_mwh": flip,
        "cheaper_at_max": cheaper(end_totals),
        "totals_at_max_cents": list(end_totals),
    }
