"""Tariff analysis: revenue mix, idle burden, band depth.

Read models over the tariff catalogue and completed sessions priced
on each tariff. Draft and retired tariffs stay visible with zero use
so catalogue hygiene problems cannot hide behind a status filter.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def revenue_mix(conn: sqlite3.Connection, mix_start: date,
                mix_end: date, limit: int = 20) -> Record:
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
        " ORDER BY revenue_cents DESC, tm.id", mix_window).fetchall()
    total_revenue = sum(int(row["revenue_cents"]) for row in rows)
    total_energy = sum(int(r["energy_mwh"]) for r in rows)
    mix_rows: list[Record] = []
    for row in rows[:limit]:
        entry = typed_row(
            row, ints=("tariff_id", "rate_cents_per_kwh", "sessions",
                       "energy_mwh", "revenue_cents", "tax_cents"),
            strs=("tariff_name", "status", "currency"))
        entry["revenue_share_permille"] = permille_of(
            as_int(entry, "revenue_cents"), total_revenue)
        entry["energy_share_permille"] = permille_of(
            as_int(entry, "energy_mwh"), total_energy)
        entry["average_amount_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"),
            as_int(entry, "sessions")) if entry["sessions"] else 0
        mix_rows.append(entry)
    return {
        "period": period_pair(mix_start, mix_end), "tariffs": mix_rows,
        "tariff_total": len(rows), "truncated": len(rows) > limit,
        "revenue_cents": total_revenue, "energy_mwh": total_energy,
        "unused_tariffs": sum(1 for row in rows if not row["sessions"]),
    }
