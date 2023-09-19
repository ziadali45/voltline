"""Session analysis: demand shape, size bands, concentration, yield.

Deeper period read models over completed sessions; every report is a
grouped query (or two) with exact integer shares, never a row loop
issuing queries. Sessions are selected by start time in the period.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def hourly_profile(conn: sqlite3.Connection, profile_start: date,
                   profile_end: date) -> Record:
    """Completed charging by start hour, all 24 hours always present.

    Empty hours read as explicit zeros so a demand curve never has
    holes; the peak hour is the earliest hour at maximum energy.
    """
    hour_bounds = period_bounds(profile_start, profile_end)
    grouped = {int(row["start_hour"]): dict(row) for row in conn.execute(
        "SELECT CAST(strftime('%H', started_at) AS INTEGER) AS start_hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes"
        " FROM sessions WHERE status = 'completed'"
        " AND started_at >= ? AND started_at < ? GROUP BY start_hour",
        hour_bounds).fetchall()}
    total_energy = sum(as_int(row, "energy_mwh") for row in grouped.values())
    hours: list[Record] = []
    for hour in range(24):
        bucket = grouped.get(hour, {"sessions": 0, "energy_mwh": 0,
                                    "revenue_cents": 0, "idle_minutes": 0})
        hours.append({
            "hour": hour, "sessions": as_int(bucket, "sessions"),
            "energy_mwh": as_int(bucket, "energy_mwh"),
            "revenue_cents": as_int(bucket, "revenue_cents"),
            "idle_minutes": as_int(bucket, "idle_minutes"),
            "energy_share_permille": permille_of(
                as_int(bucket, "energy_mwh"), total_energy)})
    peak = max(hours, key=lambda row: (as_int(row, "energy_mwh"),
                                       -as_int(row, "hour")))
    return {
        "period": period_pair(profile_start, profile_end), "hours": hours,
        "sessions": sum(as_int(row, "sessions") for row in hours),
        "energy_mwh": total_energy,
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in hours),
        "peak_hour": as_int(peak, "hour") if total_energy else None,
        "peak_energy_mwh": as_int(peak, "energy_mwh"),
    }


def energy_bands(conn: sqlite3.Connection, band_start: date,
                 band_end: date) -> Record:
    """Completed sessions by delivered-energy band, edges half-open.

    Bands are under 5 kWh, 5-20, 20-50 and 50-plus; a session landing
    exactly on an edge belongs to the higher band, stated here so the
    counts reconcile with the hourly profile totals.
    """
    band_bounds = period_bounds(band_start, band_end)
    rows = conn.execute(
        "SELECT CASE WHEN energy_mwh < 5000000 THEN 'under_5kwh'"
        " WHEN energy_mwh < 20000000 THEN '5_to_20kwh'"
        " WHEN energy_mwh < 50000000 THEN '20_to_50kwh'"
        " ELSE '50kwh_plus' END AS band, COUNT(*) AS sessions,"
        " COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes"
        " FROM sessions WHERE status = 'completed'"
        " AND started_at >= ? AND started_at < ? GROUP BY band",
        band_bounds).fetchall()
    found = {str(row["band"]): dict(row) for row in rows}
    total_sessions = sum(as_int(row, "sessions") for row in found.values())
    bands: list[Record] = []
    for label in ("under_5kwh", "5_to_20kwh", "20_to_50kwh", "50kwh_plus"):
        cell = found.get(label, {"sessions": 0, "energy_mwh": 0,
                                 "revenue_cents": 0, "idle_minutes": 0})
        cell_sessions = as_int(cell, "sessions")
        bands.append({
            "band": label, "sessions": cell_sessions,
            "energy_mwh": as_int(cell, "energy_mwh"),
            "revenue_cents": as_int(cell, "revenue_cents"),
            "idle_minutes": as_int(cell, "idle_minutes"),
            "session_share_permille": permille_of(cell_sessions, total_sessions),
            "average_amount_milli_cents": average_milli(
                as_int(cell, "revenue_cents"), cell_sessions)
            if cell_sessions else 0})
    return {
        "period": period_pair(band_start, band_end), "bands": bands,
        "sessions": total_sessions,
        "energy_mwh": sum(as_int(row, "energy_mwh") for row in bands),
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in bands),
    }


def customer_concentration(conn: sqlite3.Connection, conc_start: date,
                           conc_end: date, limit: int = 20) -> Record:
    """Revenue concentration across customers, Herfindahl-style index.

    Shares are permille of completed revenue in the period; the index
    sums squared shares scaled back to permille, so one customer
    taking everything reads 1000 and an even split reads near zero.
    Roaming sessions carry no customer and are reported separately
    rather than silently dropped from the denominator.
    """
    validate_limit(limit, maximum=250)
    conc_bounds = period_bounds(conc_start, conc_end)
    totals = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(amount_cents * (customer_id IS NULL)), 0)"
        " AS roaming_cents, COUNT(*) AS sessions FROM sessions"
        " WHERE status = 'completed' AND started_at >= ?"
        " AND started_at < ?", conc_bounds).fetchone()
    rows = conn.execute(
        "SELECT s.customer_id AS customer_id, c.name AS customer_name,"
        " COUNT(*) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents), 0) AS revenue_cents"
        " FROM sessions s JOIN customers c ON c.id = s.customer_id"
        " WHERE s.status = 'completed' AND s.started_at >= ?"
        " AND s.started_at < ? GROUP BY s.customer_id, c.name"
        " ORDER BY revenue_cents DESC, s.customer_id LIMIT ?",
        (*conc_bounds, limit)).fetchall()
    revenue = int(totals["revenue_cents"])
    customers: list[Record] = []
    index = 0
    for row in rows:
        share = permille_of(int(row["revenue_cents"]), revenue)
        index += share * share // 1000
        customers.append({
            "customer_id": int(row["customer_id"]),
            "customer_name": str(row["customer_name"]),
            "sessions": int(row["sessions"]),
            "energy_mwh": int(row["energy_mwh"]),
            "revenue_cents": int(row["revenue_cents"]),
            "revenue_share_permille": share})
    return {
        "period": period_pair(conc_start, conc_end),
        "revenue_cents": revenue, "sessions": int(totals["sessions"]),
        "roaming_revenue_cents": int(totals["roaming_cents"]),
        "concentration_index_permille": index, "customers": customers,
        "limit": limit,
    }
