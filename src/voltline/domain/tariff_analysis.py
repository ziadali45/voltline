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
    period_pair,
    permille_of,
    typed_row,
    validate_limit,
)
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def revenue_mix(conn: sqlite3.Connection, mix_start: date, mix_end: date,
                limit: int = 20) -> Record:
    """Completed revenue share per tariff, unused tariffs included."""
    validate_limit(limit, maximum=211)
    mix_bounds = period_bounds(mix_start, mix_end)
    rows = conn.execute(
        "SELECT t.id AS tariff_id, t.name AS tariff_name,"
        " t.status AS status, t.currency AS currency,"
        " t.energy_rate_cents_per_kwh AS rate_cents_per_kwh,"
        " COUNT(s.id) AS sessions,"
        " COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(s.tax_cents), 0) AS tax_cents"
        " FROM tariffs t LEFT JOIN sessions s ON s.tariff_id = t.id"
        " AND s.status = 'completed' AND s.started_at >= ?"
        " AND s.started_at < ?"
        " GROUP BY t.id, t.name, t.status, t.currency,"
        " t.energy_rate_cents_per_kwh"
        " ORDER BY revenue_cents DESC, t.id", mix_bounds).fetchall()
    total_revenue = sum(int(row["revenue_cents"]) for row in rows)
    total_energy = sum(int(row["energy_mwh"]) for row in rows)
    tariffs: list[Record] = []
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
        tariffs.append(entry)
    return {
        "period": period_pair(mix_start, mix_end), "tariffs": tariffs,
        "tariff_total": len(rows), "truncated": len(rows) > limit,
        "revenue_cents": total_revenue, "energy_mwh": total_energy,
        "unused_tariffs": sum(1 for row in rows if not row["sessions"]),
    }
