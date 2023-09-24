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


def idle_burden(conn: sqlite3.Connection, burden_start: date,
                burden_end: date) -> Record:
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
        " COALESCE(SUM(CAST((julianday(tis.ended_at)"
        " - julianday(tis.started_at)) * 1440 AS INTEGER)), 0)"
        " AS duration_minutes,"
        " COALESCE(MAX(tis.idle_minutes), 0) AS worst_idle_minutes"
        " FROM tariffs ti LEFT JOIN sessions tis ON tis.tariff_id = ti.id"
        " AND tis.status = 'completed' AND tis.started_at >= ?"
        " AND tis.started_at < ?"
        " GROUP BY ti.id, ti.name, ti.idle_fee_cents_per_min, ti.idle_grace_min"
        " ORDER BY idle_minutes DESC, ti.id", burden_bounds).fetchall()
    burden_rows: list[Record] = []
    for row in rows:
        entry = typed_row(
            row, ints=("tariff_id", "idle_fee_cents_per_min", "idle_grace_min",
                       "sessions", "sessions_with_idle", "idle_minutes",
                       "duration_minutes", "worst_idle_minutes"),
            strs=("tariff_name",))
        entry["idle_share_permille"] = permille_of(
            as_int(entry, "idle_minutes"), as_int(entry, "duration_minutes"))
        idle_sessions = as_int(entry, "sessions")
        entry["idle_per_session_milli_minutes"] = average_milli(
            as_int(entry, "idle_minutes"), idle_sessions) if idle_sessions else 0
        burden_rows.append(entry)
    return {
        "period": period_pair(burden_start, burden_end),
        "tariffs": burden_rows,
        "idle_minutes": sum(as_int(row, "idle_minutes") for row in burden_rows),
        "duration_minutes": sum(
            as_int(row, "duration_minutes") for row in burden_rows),
        "sessions_with_idle": sum(
            as_int(row, "sessions_with_idle") for row in burden_rows),
    }
