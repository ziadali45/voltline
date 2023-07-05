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
