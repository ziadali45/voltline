"""Session analysis: demand shape, size bands, concentration, yield.

Deeper period read models over completed sessions; every report is a
grouped query (or two) with exact integer shares, never a row loop
issuing queries. Sessions are selected by start time in the period.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from voltline.domain import common
from voltline.domain.common import (
    as_int,
    band_rows,
    hour_rows,
    period_pair,
    permille_of,
    typed_row,
)
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def hourly_buckets(source: Iterable[sqlite3.Row]) -> tuple[list[Record], Record]:
    """All 24 start-hour buckets from grouped completed-session rows.

    Source rows are keyed by ``hour`` and carry sessions, energy_mwh,
    revenue_cents and idle_minutes. Empty hours read as explicit
    zeros; each bucket gains its energy share and average amount.
    Returns the buckets and a totals record (sessions, energy,
    revenue, peak hour and its energy; peak is None on an empty
    period). Site peak profile and network hourly profile share
    this one transform instead of each re-deriving it.
    """
    rows = list(source)
    total_energy = sum(int(row["energy_mwh"]) for row in rows)
    buckets = hour_rows(rows, key="hour",
                        ints=("sessions", "energy_mwh", "revenue_cents", "idle_minutes"))
    for bucket in buckets:
        bucket["energy_share_permille"] = permille_of(
            as_int(bucket, "energy_mwh"), total_energy)
        bucket["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(bucket, "revenue_cents"), as_int(bucket, "sessions"))
    peak = max(buckets, key=lambda row: (as_int(row, "energy_mwh"),
                                         -as_int(row, "hour")))
    totals: Record = {
        "sessions": sum(as_int(row, "sessions") for row in buckets),
        "energy_mwh": total_energy,
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in buckets),
        "peak_hour": as_int(peak, "hour") if total_energy else None,
        "peak_energy_mwh": as_int(peak, "energy_mwh")}
    return buckets, totals


def hourly_profile(conn: sqlite3.Connection, profile_start: date,
                   profile_end: date) -> Record:
    """Completed charging by start hour, all 24 hours always present.

    Empty hours read as explicit zeros so a demand curve never has
    holes; the peak hour is the earliest hour at maximum energy.
    """
    hour_bounds = period_bounds(profile_start, profile_end)
    grouped = conn.execute(
        "SELECT CAST(strftime('%H', started_at) AS INTEGER) AS hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes"
        " FROM sessions WHERE status = 'completed'"
        " AND started_at >= ? AND started_at < ? GROUP BY hour",
        hour_bounds).fetchall()
    hours, totals = hourly_buckets(grouped)
    return {
        "period": period_pair(profile_start, profile_end), "hours": hours,
        "sessions": totals["sessions"], "energy_mwh": totals["energy_mwh"],
        "revenue_cents": totals["revenue_cents"],
        "peak_hour": totals["peak_hour"],
        "peak_energy_mwh": totals["peak_energy_mwh"],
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
    total_sessions = sum(int(row["sessions"]) for row in rows)
    bands = band_rows(rows, key="band",
                      labels=("under_5kwh", "5_to_20kwh", "20_to_50kwh", "50kwh_plus"),
                      ints=("sessions", "energy_mwh", "revenue_cents", "idle_minutes"))
    for band_entry in bands:
        band_sessions = as_int(band_entry, "sessions")
        band_entry["session_share_permille"] = permille_of(
            band_sessions, total_sessions)
        band_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(band_entry, "revenue_cents"), band_sessions)
    return {
        "period": period_pair(band_start, band_end), "bands": bands,
        "sessions": total_sessions,
        **common.totals_of(bands, ("energy_mwh", "revenue_cents")),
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
    common.validate_limit(limit, maximum=251)
    conc_bounds = period_bounds(conc_start, conc_end)
    totals = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(amount_cents * (customer_id IS NULL)), 0)"
        " AS roaming_cents, COUNT(*) AS sessions FROM sessions"
        " WHERE status = 'completed' AND started_at >= ?"
        " AND started_at < ?", conc_bounds).fetchone()
    rows = conn.execute(
        "SELECT cs.customer_id AS customer_id, c.name AS customer_name,"
        " COUNT(*) AS sessions, COALESCE(SUM(cs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cs.amount_cents), 0) AS revenue_cents"
        " FROM sessions cs JOIN customers c ON c.id = cs.customer_id"
        " WHERE cs.status = 'completed' AND cs.started_at >= ?"
        " AND cs.started_at < ? GROUP BY cs.customer_id, c.name"
        " ORDER BY revenue_cents DESC, cs.customer_id LIMIT ?",
        (*conc_bounds, limit)).fetchall()
    revenue = int(totals["revenue_cents"])
    concentration_rows: list[Record] = []
    concentration = 0
    for row in rows:
        entry = typed_row(row, ints=("customer_id", "sessions", "energy_mwh",
                                     "revenue_cents"),
                          strs=("customer_name",))
        share = permille_of(as_int(entry, "revenue_cents"), revenue)
        concentration += share * share // 1000
        entry["revenue_share_permille"] = share
        concentration_rows.append(entry)
    return {
        "period": period_pair(conc_start, conc_end),
        "revenue_cents": revenue, "sessions": int(totals["sessions"]),
        "roaming_revenue_cents": int(totals["roaming_cents"]),
        "concentration_index_permille": concentration,
        "customers": concentration_rows, "limit": limit,
    }
