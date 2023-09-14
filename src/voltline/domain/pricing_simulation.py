"""Tariff simulation: break-even, band earnings, repricing periods.

Read-only what-if analysis over completed sessions, priced with the
same pure arithmetic as live quotes (see pricing.price_for) so a
simulation cannot drift from what drivers would actually be charged.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, load, period_pair
from voltline.domain.pricing import price_for, select_band, select_band_from, tariff_bands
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
    The scan is deliberate: minimum charges and tax rounding make the
    cheaper side non-monotonic by a cent near equality, so a binary
    search could skip the first flip; at most 1000 pure integer
    pricings, no queries inside the loop.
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
        candidate_tariff = load(conn, "tariff", candidate)
        rate, label = select_band(conn, candidate, moment)
        sides.append((candidate, candidate_tariff, rate, label))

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


def band_earnings(
    conn: sqlite3.Connection, tariff_id: int,
    period_start: date, period_end: date,
) -> Record:
    """Completed-session revenue split by the band covering each start.

    Band labels are not stored on sessions (the rate decision is), so
    each session's start minute is re-matched against current bands;
    sessions outside every band count as ``base``. If bands were
    edited since, the split reflects today's configuration and the
    stored amounts still sum to the tariff's actual revenue.
    """
    earnings_tariff = load(conn, "tariff", tariff_id)
    earnings_bands = tariff_bands(conn, tariff_id)
    rows = conn.execute(
        "SELECT started_at, energy_mwh, amount_cents FROM sessions"
        " WHERE tariff_id = ? AND status = 'completed'"
        " AND ended_at >= ? AND ended_at < ? ORDER BY started_at, id",
        (tariff_id, *period_bounds(period_start, period_end)),
    ).fetchall()
    buckets: dict[str, dict[str, int]] = {}
    for earnings_row in rows:
        _rate, label = select_band_from(earnings_tariff, earnings_bands,
                                        parse_ts(str(earnings_row["started_at"])))
        bucket = buckets.setdefault(
            label or "base", {"sessions": 0, "energy_mwh": 0, "revenue_cents": 0})
        bucket["sessions"] += 1
        bucket["energy_mwh"] += int(earnings_row["energy_mwh"])
        bucket["revenue_cents"] += int(earnings_row["amount_cents"])
    total_revenue = sum(b["revenue_cents"] for b in buckets.values())
    bands = [{
        "band_label": label, **values,
        "revenue_share_permille": round_ratio(values["revenue_cents"] * 1000,
                                              total_revenue)
        if total_revenue else 0,
    } for label, values in sorted(buckets.items(),
                                  key=lambda item: -item[1]["revenue_cents"])]
    return {
        "tariff_id": tariff_id, "sessions": len(rows),
        "period": period_pair(period_start, period_end), "bands": bands,
        "revenue_cents": total_revenue,
    }


def simulate_tariff_change(
    conn: sqlite3.Connection, tariff_id: int,
    period_start: date, period_end: date, *,
    rate_delta_cents: int = 0, session_fee_delta_cents: int = 0,
) -> Record:
    """What completed sessions would have paid under adjusted pricing.

    Each session is repriced with the band rate it actually faced
    shifted by ``rate_delta_cents`` (base-rate sessions shift from the
    base rate) and the session fee shifted likewise; tax and minimum
    charge follow the tariff. Stored amounts are never touched.
    A delta that would drive a rate or fee below zero is refused
    rather than clamped, since a clamped simulation lies quietly.
    """
    simulated_tariff = load(conn, "tariff", tariff_id)
    base_rate = as_int(simulated_tariff, "energy_rate_cents_per_kwh")
    new_fee = as_int(simulated_tariff, "session_fee_cents") + session_fee_delta_cents
    if base_rate + rate_delta_cents < 0 or new_fee < 0:
        raise ValidationError(
            "deltas would drive the rate or session fee below zero",
            code="negative_price",
        )
    adjusted = {**simulated_tariff, "session_fee_cents": new_fee}
    simulation_bands = tariff_bands(conn, tariff_id)
    rows = conn.execute(
        "SELECT started_at, energy_mwh, amount_cents, idle_minutes"
        " FROM sessions WHERE tariff_id = ? AND status = 'completed'"
        " AND ended_at >= ? AND ended_at < ? ORDER BY id",
        (tariff_id, *period_bounds(period_start, period_end)),
    ).fetchall()
    stored = simulated = 0
    for simulation_row in rows:
        rate, label = select_band_from(simulated_tariff, simulation_bands,
                                       parse_ts(str(simulation_row["started_at"])))
        if rate + rate_delta_cents < 0:
            raise ValidationError(
                f"band {label!r} rate would go below zero",
                code="negative_price",
            )
        price = price_for(adjusted, rate + rate_delta_cents, label,
                          energy_mwh=int(simulation_row["energy_mwh"]),
                          idle_minutes=int(simulation_row["idle_minutes"]))
        stored += int(simulation_row["amount_cents"])
        simulated += price.total_cents
    return {
        "tariff_id": tariff_id, "rate_delta_cents": rate_delta_cents,
        "period": period_pair(period_start, period_end), "sessions": len(rows),
        "session_fee_delta_cents": session_fee_delta_cents,
        "stored_revenue_cents": stored,
        "simulated_revenue_cents": simulated,
        "delta_cents": simulated - stored,
        "avg_delta_cents_milli": average_milli(simulated - stored, len(rows))
        if rows else 0,
    }
