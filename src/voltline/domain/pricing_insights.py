"""Tariff read models: band coverage, comparison, curves, simulation.

Pricing itself lives in :mod:`voltline.domain.pricing`; these helpers
load a tariff (and its bands) once and reuse the exact integer quote
arithmetic, so a simulation can never drift from what a session would
actually be charged. Simulations are read-only: they report what a
change would have done, they never rewrite stored session amounts.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import as_int, load
from voltline.domain.pricing import price_for, quote, select_band
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import list_records
from voltline.specs import get_entity
from voltline.store import Record
from voltline.timeutil import now_utc

MINUTES_PER_WEEK = 7 * 24 * 60


def _bands(conn: sqlite3.Connection, tariff_id: int) -> list[Record]:
    bands, _total = list_records(
        conn, get_entity("tariff_band"), filters={"tariff_id": tariff_id},
        limit=1000,
    )
    return bands


def _band_intervals(band: Record) -> list[tuple[int, int, int]]:
    """(day, start, end) minute intervals; wrapping bands split at midnight."""
    start, end = as_int(band, "start_minute"), as_int(band, "end_minute")
    mask = as_int(band, "days_mask")
    spans = [(0, 1440)] if start == end else (
        [(start, end)] if start < end else [(start, 1440), (0, end)])
    return [(day, lo, hi) for day in range(7) if mask & (1 << day)
            for lo, hi in spans]


def band_coverage(conn: sqlite3.Connection, tariff_id: int) -> Record:
    """Minutes of the week each band covers, overlaps and uncovered time.

    Overlaps matter because ``select_band`` refuses to price when two
    bands match: an overlap found here is a future failed session
    start. Uncovered minutes fall back to the tariff base rate, which
    is reported alongside so the fallback is never implicit.
    """
    tariff = load(conn, "tariff", tariff_id)
    bands = _bands(conn, tariff_id)
    covered: set[tuple[int, int]] = set()
    overlaps: list[Record] = []
    band_rows: list[Record] = []
    interval_sets: list[tuple[str, set[tuple[int, int]]]] = []
    for band in bands:
        minutes = {(day, minute) for day, lo, hi in _band_intervals(band)
                   for minute in range(lo, hi)}
        interval_sets.append((str(band["label"]), minutes))
        covered |= minutes
        band_rows.append({
            "label": band["label"], "rate_cents_per_kwh": band["rate_cents_per_kwh"],
            "weekly_minutes": len(minutes),
            "coverage_permille": round_ratio(len(minutes) * 1000, MINUTES_PER_WEEK),
        })
    for index, (label, minutes) in enumerate(interval_sets):
        for other_label, other in interval_sets[index + 1:]:
            shared = len(minutes & other)
            if shared:
                overlaps.append({"bands": [label, other_label],
                                 "shared_weekly_minutes": shared})
    return {
        "tariff_id": tariff_id, "base_rate_cents_per_kwh":
            as_int(tariff, "energy_rate_cents_per_kwh"),
        "bands": band_rows, "overlaps": overlaps,
        "covered_weekly_minutes": len(covered),
        "uncovered_weekly_minutes": MINUTES_PER_WEEK - len(covered),
        "coverage_permille": round_ratio(len(covered) * 1000, MINUTES_PER_WEEK),
    }


def compare_tariffs(
    conn: sqlite3.Connection, tariff_ids: str, *, energy_mwh: int,
    idle_minutes: int = 0, started_at: datetime | None = None,
) -> Record:
    """Quote the same charge on several tariffs, cheapest first.

    ``tariff_ids`` is the comma list operators paste from a listing;
    it is parsed strictly (no empty or repeated ids silently dropped)
    because a comparison missing a tariff looks like a saving.
    """
    try:
        ids = [int(part) for part in tariff_ids.split(",") if part.strip()]
    except ValueError:
        raise ValidationError(
            f"tariff ids must be comma-separated integers: {tariff_ids!r}",
            code="bad_tariff_ids",
        ) from None
    if len(ids) < 2 or len(set(ids)) != len(ids):
        raise ValidationError("compare needs at least two distinct tariffs",
                              code="bad_tariff_ids")
    when = started_at or now_utc()
    rows: list[Record] = []
    for tariff_id in ids:
        tariff = load(conn, "tariff", tariff_id)
        price = quote(conn, tariff_id, energy_mwh=energy_mwh,
                      idle_minutes=idle_minutes, started_at=when)
        rows.append({"tariff_id": tariff_id, "name": tariff["name"],
                     "status": tariff["status"], **price.as_dict()})
    rows.sort(key=lambda row: (as_int(row, "total_cents"), as_int(row, "tariff_id")))
    cheapest = as_int(rows[0], "total_cents")
    dearest = as_int(rows[-1], "total_cents")
    for row in rows:
        row["extra_vs_cheapest_cents"] = as_int(row, "total_cents") - cheapest
    return {
        "energy_mwh": energy_mwh, "idle_minutes": idle_minutes,
        "started_at": when.isoformat(), "quotes": rows,
        "cheapest_tariff_id": rows[0]["tariff_id"],
        "saving_vs_dearest_cents": dearest - cheapest,
    }
