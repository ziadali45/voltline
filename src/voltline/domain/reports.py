"""Operational reports over completed sessions and network state.

Every report is one grouped SQL query (or two), never a Python loop
over rows. Averages are exact integer milli-units via
:func:`voltline.money.average_milli`; empty inputs return explicit
zero/empty results rather than dividing by zero or inventing values.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def query_rows(conn: sqlite3.Connection, sql: str, params: tuple[object, ...] = ()) -> list[Record]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def period_rows(
    conn: sqlite3.Connection,
    sql: str,
    period_start: date,
    period_end: date,
    *extra: object,
) -> list[Record]:
    """Rows for a period report: bounds are always the first parameters."""
    return query_rows(conn, sql, (*period_bounds(period_start, period_end), *extra))


def query_one(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> Record:
    """The single aggregate row of a report query, as a record."""
    return dict(conn.execute(sql, params).fetchone())


def revenue_by_site(conn: sqlite3.Connection, period_start: date, period_end: date) -> list[Record]:
    return period_rows(
        conn,
        """SELECT si.id AS site_id, si.code AS site_code, si.name AS site_name,
               COUNT(s.id) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,
               COALESCE(SUM(s.amount_cents), 0) AS revenue_cents,
               COALESCE(SUM(s.tax_cents), 0) AS tax_cents
        FROM sites si LEFT JOIN charge_points cp ON cp.site_id = si.id
        LEFT JOIN connectors c ON c.charge_point_id = cp.id
        LEFT JOIN sessions s ON s.connector_id = c.id
             AND s.status = 'completed' AND s.ended_at >= ? AND s.ended_at < ?
        GROUP BY si.id, si.code, si.name
        ORDER BY revenue_cents DESC, si.id
        """,
        period_start,
        period_end,
    )


def revenue_by_tariff(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> list[Record]:
    return period_rows(
        conn,
        """SELECT t.id AS tariff_id, t.name AS tariff_name,
               COUNT(s.id) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,
               COALESCE(SUM(s.amount_cents), 0) AS revenue_cents
        FROM tariffs t
        LEFT JOIN sessions s ON s.tariff_id = t.id
             AND s.status = 'completed' AND s.ended_at >= ? AND s.ended_at < ? GROUP BY t.id, t.name
        ORDER BY revenue_cents DESC, t.id
        """,
        period_start,
        period_end,
    )


def revenue_by_day(conn: sqlite3.Connection, period_start: date, period_end: date) -> list[Record]:
    return period_rows(
        conn,
        """SELECT substr(ended_at, 1, 10) AS day, COUNT(*) AS sessions,
               SUM(energy_mwh) AS energy_mwh, SUM(amount_cents) AS revenue_cents
        FROM sessions WHERE status = 'completed' AND ended_at >= ? AND ended_at < ?
        GROUP BY day ORDER BY day
        """,
        period_start,
        period_end,
    )


def connector_status_counts(conn: sqlite3.Connection) -> list[Record]:
    return query_rows(
        conn,
        """SELECT c.status AS status, c.standard AS standard,
               COUNT(*) AS connectors
        FROM connectors c GROUP BY c.status, c.standard
        ORDER BY c.status, c.standard
        """,
    )


def site_utilisation(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> list[Record]:
    """Completed-session minutes per connector-hour available, in permille.

    The denominator is connectors x period minutes; the numerator sums
    session durations in whole minutes computed in SQL from epoch
    seconds, so no rows are loaded into Python.
    """
    period_minutes = (period_end - period_start).days * 24 * 60 + 24 * 60
    rows = period_rows(
        conn,
        """
        SELECT si.id AS site_id, si.code AS site_code,
               COUNT(DISTINCT c.id) AS connectors, COUNT(s.id) AS sessions,
               COALESCE(SUM(CAST(ROUND((julianday(s.ended_at)
                    - julianday(s.started_at)) * 1440) AS INTEGER)), 0)
                    AS busy_minutes
        FROM sites si LEFT JOIN charge_points cp ON cp.site_id = si.id
        LEFT JOIN connectors c ON c.charge_point_id = cp.id
        LEFT JOIN sessions s ON s.connector_id = c.id
             AND s.status = 'completed' AND s.ended_at >= ? AND s.ended_at < ?
        GROUP BY si.id, si.code ORDER BY si.id
        """,
        period_start,
        period_end,
    )
    for row in rows:
        connectors = as_int(row, "connectors")
        capacity = connectors * period_minutes
        busy = as_int(row, "busy_minutes")
        row["utilisation_permille"] = (busy * 1000) // capacity if capacity else 0
    return rows


def session_statistics(conn: sqlite3.Connection, period_start: date, period_end: date) -> Record:
    row = query_one(
        conn,
        """
        SELECT COUNT(*) AS sessions,
               COALESCE(SUM(energy_mwh), 0) AS energy_mwh,
               COALESCE(SUM(amount_cents), 0) AS revenue_cents,
               COALESCE(SUM(idle_minutes), 0) AS idle_minutes,
               COALESCE(MAX(energy_mwh), 0) AS max_energy_mwh,
               COALESCE(SUM(CAST(ROUND((julianday(ended_at)
                    - julianday(started_at)) * 1440) AS INTEGER)), 0)
                    AS duration_minutes
        FROM sessions WHERE status = 'completed' AND ended_at >= ? AND ended_at < ?
        """,
        period_bounds(period_start, period_end),
    )
    sessions = as_int(row, "sessions")
    return {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "sessions": sessions,
        "energy_mwh": as_int(row, "energy_mwh"),
        "revenue_cents": as_int(row, "revenue_cents"),
        "idle_minutes": as_int(row, "idle_minutes"),
        "max_energy_mwh": as_int(row, "max_energy_mwh"),
        "avg_energy_mwh_milli": average_milli(as_int(row, "energy_mwh"), sessions)
        if sessions
        else 0,
        "avg_amount_cents_milli": average_milli(as_int(row, "revenue_cents"), sessions)
        if sessions
        else 0,
        "avg_duration_minutes_milli": average_milli(as_int(row, "duration_minutes"), sessions)
        if sessions
        else 0,
    }
