"""Session analysis: demand shape, size bands, concentration, yield.

Deeper period read models over completed sessions; every report is a
grouped query (or two) with exact integer shares, never a row loop
issuing queries. Sessions are selected by start time in the period.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def hourly_buckets(found: dict[int, Record]) -> tuple[list[Record], Record]:
    """All 24 start-hour buckets from grouped completed-session rows.

    ``found`` maps hour to a row carrying sessions, energy_mwh,
    revenue_cents and idle_minutes. Empty hours read as explicit
    zeros; each bucket gains its energy share and average amount.
    Returns the buckets and a totals record (sessions, energy,
    revenue, peak hour and its energy; peak is None on an empty
    period). Site peak profile and network hourly profile share
    this one transform instead of each re-deriving it.
    """
    total_energy = sum(as_int(row, "energy_mwh") for row in found.values())
    buckets: list[Record] = []
    for hour in range(24):
        source = found.get(hour, {})
        bucket_sessions = as_int(source, "sessions") if source else 0
        bucket_energy = as_int(source, "energy_mwh") if source else 0
        bucket_revenue = as_int(source, "revenue_cents") if source else 0
        buckets.append({
            "hour": hour, "sessions": bucket_sessions,
            "energy_mwh": bucket_energy, "revenue_cents": bucket_revenue,
            "idle_minutes": as_int(source, "idle_minutes") if source else 0,
            "energy_share_permille": permille_of(bucket_energy, total_energy),
            "average_amount_milli_cents": average_milli(
                bucket_revenue, bucket_sessions) if bucket_sessions else 0})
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
    grouped = {int(row["start_hour"]): dict(row) for row in conn.execute(
        "SELECT CAST(strftime('%H', started_at) AS INTEGER) AS start_hour,"
        " COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes"
        " FROM sessions WHERE status = 'completed'"
        " AND started_at >= ? AND started_at < ? GROUP BY start_hour",
        hour_bounds).fetchall()}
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
    validate_limit(limit, maximum=251)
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


def connector_yield(conn: sqlite3.Connection, yield_start: date,
                    yield_end: date, limit: int = 20) -> Record:
    """Revenue and energy per installed kW, connector by connector.

    Idle connectors still appear with zero yield: a plug earning
    nothing against its nameplate is exactly what this report exists
    to surface. Ranking is by revenue per kW, ties by connector id.
    """
    validate_limit(limit, maximum=500)
    yield_bounds = period_bounds(yield_start, yield_end)
    rows = conn.execute(
        "SELECT yp.id AS connector_id, yp.label AS label,"
        " yp.standard AS standard, yp.max_power_kw AS max_power_kw,"
        " yp.status AS status, ypoint.serial AS charge_point_serial,"
        " ysite.code AS site_code, COUNT(ys.id) AS sessions,"
        " COALESCE(SUM(ys.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ys.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(ys.idle_minutes), 0) AS idle_minutes"
        " FROM connectors yp"
        " JOIN charge_points ypoint ON ypoint.id = yp.charge_point_id"
        " JOIN sites ysite ON ysite.id = ypoint.site_id"
        " LEFT JOIN sessions ys ON ys.connector_id = yp.id"
        " AND ys.status = 'completed' AND ys.started_at >= ?"
        " AND ys.started_at < ?"
        " GROUP BY yp.id, yp.label, yp.standard, yp.max_power_kw,"
        " yp.status, ypoint.serial, ysite.code", yield_bounds).fetchall()
    yield_rows: list[Record] = []
    for row in rows:
        entry = typed_row(
            row, ints=("connector_id", "max_power_kw", "sessions",
                       "energy_mwh", "revenue_cents", "idle_minutes"),
            strs=("label", "standard", "status", "site_code",
                  "charge_point_serial"))
        nameplate = as_int(entry, "max_power_kw")
        entry["revenue_per_kw_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"), nameplate) if nameplate else 0
        entry["energy_per_kw_milli_mwh"] = average_milli(
            as_int(entry, "energy_mwh"), nameplate) if nameplate else 0
        yield_rows.append(entry)
    yield_rows.sort(key=lambda r: (-as_int(r, "revenue_per_kw_milli_cents"),
                                   as_int(r, "connector_id")))
    return {
        "period": period_pair(yield_start, yield_end),
        "connectors": yield_rows[:limit], "connector_total": len(yield_rows),
        "truncated": len(yield_rows) > limit, "limit": limit,
        "revenue_cents": sum(as_int(r, "revenue_cents") for r in yield_rows),
    }


def day_type_mix(conn: sqlite3.Connection, daytype_start: date,
                 daytype_end: date) -> Record:
    """Weekday against weekend completed charging, per active day.

    Averages divide by days that actually saw a completed session of
    that type, not calendar days, so a network closed on Sundays is
    not diluted by days it never traded.
    """
    daytype_bounds = period_bounds(daytype_start, daytype_end)
    rows = conn.execute(
        "SELECT CASE WHEN strftime('%w', dt.started_at) IN ('0', '6')"
        " THEN 'weekend' ELSE 'weekday' END AS day_type,"
        " COUNT(*) AS sessions,"
        " COUNT(DISTINCT substr(dt.started_at, 1, 10)) AS active_days,"
        " COALESCE(SUM(dt.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(dt.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(dt.idle_minutes), 0) AS idle_minutes"
        " FROM sessions dt WHERE dt.status = 'completed'"
        " AND dt.started_at >= ? AND dt.started_at < ? GROUP BY day_type",
        daytype_bounds).fetchall()
    found = {str(row["day_type"]): dict(row) for row in rows}
    total_revenue = sum(as_int(row, "revenue_cents") for row in found.values())
    kinds: list[Record] = []
    for label in ("weekday", "weekend"):
        cell = found.get(label, {"sessions": 0, "active_days": 0,
                                 "energy_mwh": 0, "revenue_cents": 0,
                                 "idle_minutes": 0})
        active = as_int(cell, "active_days")
        kinds.append({
            "day_type": label, "sessions": as_int(cell, "sessions"),
            "active_days": active, "energy_mwh": as_int(cell, "energy_mwh"),
            "revenue_cents": as_int(cell, "revenue_cents"),
            "idle_minutes": as_int(cell, "idle_minutes"), "traded": active > 0,
            "revenue_share_permille": permille_of(
                as_int(cell, "revenue_cents"), total_revenue),
            "sessions_per_active_day_milli": average_milli(
                as_int(cell, "sessions"), active) if active else 0,
            "revenue_per_active_day_milli_cents": average_milli(
                as_int(cell, "revenue_cents"), active) if active else 0})
    return {
        "period": period_pair(daytype_start, daytype_end), "day_types": kinds,
        "sessions": sum(as_int(row, "sessions") for row in kinds),
        "revenue_cents": total_revenue, "day_type_count": len(kinds),
        "energy_mwh": sum(as_int(row, "energy_mwh") for row in kinds),
    }
