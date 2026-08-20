"""Tariff analysis: revenue mix, idle burden, band depth.

Read models over the tariff catalogue and completed sessions priced
on each tariff. Draft and retired tariffs stay visible with zero use
so catalogue hygiene problems cannot hide behind a status filter.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    period_pair,
    permille_of,
    rows_sum,
    totals_of,
    typed_row,
    validate_limit,
)
from voltline.money import average_milli, average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def revenue_mix(
    conn: sqlite3.Connection, mix_start: date, mix_end: date, limit: int = 20
) -> Record:
    """Completed revenue share per tariff, unused tariffs included."""
    validate_limit(limit, maximum=211)
    mix_window = period_bounds(mix_start, mix_end)
    rows = conn.execute(
        "SELECT tm.id AS tariff_id, tm.name AS tariff_name,"
        " tm.status AS status, tm.currency AS currency,"
        " tm.energy_rate_cents_per_kwh AS rate_cents_per_kwh,"
        " COUNT(tms.id) AS sessions,"
        " COALESCE(SUM(tms.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(tms.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(tms.tax_cents), 0) AS tax_cents"
        " FROM tariffs tm LEFT JOIN sessions tms ON tms.tariff_id = tm.id"
        " AND tms.status = 'completed' AND tms.started_at >= ?"
        " AND tms.started_at < ?"
        " GROUP BY tm.id, tm.name, tm.status, tm.currency,"
        " tm.energy_rate_cents_per_kwh"
        " ORDER BY revenue_cents DESC, tm.id",
        mix_window,
    ).fetchall()
    mix_revenue_total = rows_sum(rows, "revenue_cents")
    mix_energy_total = rows_sum(rows, "energy_mwh")
    mix_rows: list[Record] = []
    for row in rows[:limit]:
        entry = typed_row(
            row,
            ints=(
                "tariff_id",
                "rate_cents_per_kwh",
                "sessions",
                "energy_mwh",
                "revenue_cents",
                "tax_cents",
            ),
            strs=("tariff_name", "status", "currency"),
        )
        entry["revenue_share_permille"] = permille_of(
            as_int(entry, "revenue_cents"), mix_revenue_total
        )
        entry["energy_share_permille"] = permille_of(as_int(entry, "energy_mwh"), mix_energy_total)
        entry["average_amount_milli_cents"] = (
            average_milli(as_int(entry, "revenue_cents"), as_int(entry, "sessions"))
            if entry["sessions"]
            else 0
        )
        mix_rows.append(entry)
    return {
        "period": period_pair(mix_start, mix_end),
        "tariffs": mix_rows,
        "tariff_total": len(rows),
        "truncated": len(rows) > limit,
        "revenue_cents": mix_revenue_total,
        "energy_mwh": mix_energy_total,
        "unused_tariffs": sum(1 for row in rows if not row["sessions"]),
    }


def idle_burden(conn: sqlite3.Connection, burden_start: date, burden_end: date) -> Record:
    """Idle dwell against session duration, tariff by tariff.

    Duration is whole minutes between start and end in SQL; idle
    share is idle minutes over that duration. Tariffs whose sessions
    never idle still appear, because a zero here is the policy
    working, not missing data.
    """
    burden_bounds = period_bounds(burden_start, burden_end)
    rows = conn.execute(
        "SELECT ti.id AS tariff_id, ti.name AS tariff_name,"
        " ti.idle_fee_cents_per_min AS idle_fee_cents_per_min,"
        " ti.idle_grace_min AS idle_grace_min, COUNT(tis.id) AS sessions,"
        " COALESCE(SUM(tis.idle_minutes > 0), 0) AS sessions_with_idle,"
        " COALESCE(SUM(tis.idle_minutes), 0) AS idle_minutes,"
        " COALESCE(SUM(CAST(ROUND((julianday(tis.ended_at)"
        " - julianday(tis.started_at)) * 1440) AS INTEGER)), 0)"
        " AS duration_minutes,"
        " COALESCE(MAX(tis.idle_minutes), 0) AS worst_idle_minutes"
        " FROM tariffs ti LEFT JOIN sessions tis ON tis.tariff_id = ti.id"
        " AND tis.status = 'completed' AND tis.started_at >= ?"
        " AND tis.started_at < ?"
        " GROUP BY ti.id, ti.name, ti.idle_fee_cents_per_min, ti.idle_grace_min"
        " ORDER BY idle_minutes DESC, ti.id",
        burden_bounds,
    ).fetchall()
    burden_rows: list[Record] = []
    for row in rows:
        entry = typed_row(
            row,
            ints=(
                "tariff_id",
                "idle_fee_cents_per_min",
                "idle_grace_min",
                "sessions",
                "sessions_with_idle",
                "idle_minutes",
                "duration_minutes",
                "worst_idle_minutes",
            ),
            strs=("tariff_name",),
        )
        entry["idle_share_permille"] = permille_of(
            as_int(entry, "idle_minutes"), as_int(entry, "duration_minutes")
        )
        idle_sessions = as_int(entry, "sessions")
        entry["idle_per_session_milli_minutes"] = (
            average_milli(as_int(entry, "idle_minutes"), idle_sessions) if idle_sessions else 0
        )
        burden_rows.append(entry)
    return {
        "period": period_pair(burden_start, burden_end),
        "tariffs": burden_rows,
        **totals_of(burden_rows, ("idle_minutes", "duration_minutes", "sessions_with_idle")),
    }


def band_depth(conn: sqlite3.Connection, limit: int = 20) -> Record:
    """Time-of-use band depth per tariff: coverage and rate spread.

    Bands are preloaded once and grouped in Python; a wrapping band
    (end before start) covers through midnight, and start equal to
    end covers the whole day. Covered minutes are summed per band,
    so overlapping bands can exceed a week and that excess is the
    overlap signal, reported rather than normalised away.
    """
    validate_limit(limit, maximum=223)
    tariffs = conn.execute(
        "SELECT id, name, status, energy_rate_cents_per_kwh FROM tariffs ORDER BY id"
    ).fetchall()
    bands_by_tariff: dict[int, list[Record]] = {}
    for band in conn.execute(
        "SELECT tariff_id, start_minute, end_minute, days_mask,"
        " rate_cents_per_kwh FROM tariff_bands ORDER BY tariff_id, id"
    ):
        bands_by_tariff.setdefault(int(band["tariff_id"]), []).append(dict(band))
    depth: list[Record] = []
    for tariff in tariffs:
        tariff_bands = bands_by_tariff.get(int(tariff["id"]), [])
        covered = 0
        rates: list[int] = []
        for band in tariff_bands:
            start_minute = as_int(band, "start_minute")
            end_minute = as_int(band, "end_minute")
            span = (end_minute - start_minute) % 1440 or 1440
            covered += span * bin(as_int(band, "days_mask") & 0x7F).count("1")
            rates.append(as_int(band, "rate_cents_per_kwh"))
        depth.append(
            {
                "tariff_id": int(tariff["id"]),
                "tariff_name": str(tariff["name"]),
                "status": str(tariff["status"]),
                "base_rate_cents_per_kwh": int(tariff["energy_rate_cents_per_kwh"]),
                "bands": len(tariff_bands),
                "covered_minutes_per_week": covered,
                "week_minutes": 7 * 1440,
                "coverage_permille": permille_of(covered, 7 * 1440),
                "cheapest_band_rate_cents": min(rates) if rates else None,
                "dearest_band_rate_cents": max(rates) if rates else None,
                "rate_spread_cents": (max(rates) - min(rates)) if rates else 0,
            }
        )
    depth.sort(key=lambda row: (-as_int(row, "covered_minutes_per_week"), as_int(row, "tariff_id")))
    return {
        "tariffs": depth[:limit],
        "tariff_total": len(depth),
        "truncated": len(depth) > limit,
        "limit": limit,
        "tariffs_without_bands": sum(1 for row in depth if not row["bands"]),
        "bands_total": sum(as_int(row, "bands") for row in depth),
    }


def band_mask_mix(conn: sqlite3.Connection) -> Record:
    """Time-of-use bands by which days they cover.

    Daily, weekday-only and weekend-only bands are deliberate
    pricing shapes; a custom mask is where a typo hides, so it is
    counted apart with its rate spread visible.
    """
    mask_source = conn.execute(
        "SELECT CASE WHEN tb.days_mask = 127 THEN 'daily'"
        " WHEN tb.days_mask = 31 THEN 'weekdays'"
        " WHEN tb.days_mask = 96 THEN 'weekend'"
        " ELSE 'custom' END AS mask_kind, COUNT(*) AS bands,"
        " COUNT(DISTINCT tb.tariff_id) AS tariffs,"
        " COALESCE(SUM(tb.rate_cents_per_kwh), 0) AS rate_total,"
        " COALESCE(MIN(tb.rate_cents_per_kwh), 0) AS min_rate_cents,"
        " COALESCE(MAX(tb.rate_cents_per_kwh), 0) AS max_rate_cents"
        " FROM tariff_bands tb GROUP BY mask_kind"
    ).fetchall()
    mask_total = rows_sum(mask_source, "bands")
    mask_rows = band_rows(
        mask_source,
        key="mask_kind",
        labels=("daily", "weekdays", "weekend", "custom"),
        ints=("bands", "tariffs", "rate_total", "min_rate_cents", "max_rate_cents"),
    )
    for mask_entry in mask_rows:
        mask_bands = as_int(mask_entry, "bands")
        mask_entry["share_permille"] = permille_of(mask_bands, mask_total)
        mask_entry["average_rate_milli_cents"] = average_milli_or_zero(
            as_int(mask_entry, "rate_total"), mask_bands
        )
        del mask_entry["rate_total"]
    return {
        "masks": mask_rows,
        "bands": mask_total,
        "tariffs_with_bands": conn.execute(
            "SELECT COUNT(DISTINCT tariff_id) AS n FROM tariff_bands"
        ).fetchone()["n"],
    }


def band_start_profile(conn: sqlite3.Connection) -> Record:
    """Time-of-use bands by the part of day they start in.

    Evening-start bands carry peak pricing; a catalogue with no
    morning-start band prices the commute at overnight rates by
    accident. Rate spread rides beside the count per daypart.
    """
    bstart_source = conn.execute(
        "SELECT CASE WHEN tbs.start_minute < 360 THEN 'overnight'"
        " WHEN tbs.start_minute < 660 THEN 'morning'"
        " WHEN tbs.start_minute < 1020 THEN 'midday'"
        " ELSE 'evening' END AS daypart, COUNT(*) AS bands,"
        " COUNT(DISTINCT tbs.tariff_id) AS tariffs,"
        " COALESCE(SUM(tbs.rate_cents_per_kwh), 0) AS rate_total,"
        " COALESCE(MIN(tbs.rate_cents_per_kwh), 0) AS min_rate_cents,"
        " COALESCE(MAX(tbs.rate_cents_per_kwh), 0) AS max_rate_cents,"
        " COALESCE(SUM(tbs.days_mask = 127), 0) AS daily_bands"
        " FROM tariff_bands tbs GROUP BY daypart"
    ).fetchall()
    bstart_total = rows_sum(bstart_source, "bands")
    bstart_rows = band_rows(
        bstart_source,
        key="daypart",
        labels=("overnight", "morning", "midday", "evening"),
        ints=("bands", "tariffs", "rate_total", "min_rate_cents", "max_rate_cents", "daily_bands"),
    )
    for bstart_entry in bstart_rows:
        bstart_count = as_int(bstart_entry, "bands")
        bstart_entry["share_permille"] = permille_of(bstart_count, bstart_total)
        bstart_entry["average_rate_milli_cents"] = average_milli_or_zero(
            as_int(bstart_entry, "rate_total"), bstart_count
        )
        del bstart_entry["rate_total"]
    bstart_peak = max(bstart_rows, key=lambda r: as_int(r, "max_rate_cents"))
    return {
        "dayparts": bstart_rows,
        "bands": bstart_total,
        "peak_daypart": bstart_peak["daypart"],
        "daily_bands": sum(as_int(r, "daily_bands") for r in bstart_rows),
    }
