"""Operations reports: faults, customers, roaming, billing health."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.reports import query_rows
from voltline.errors import ValidationError
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_summary(conn: sqlite3.Connection) -> list[Record]:
    """Open faults by severity plus mean time to resolve, exact minutes."""
    rows = query_rows(
        conn,
        """
        SELECT severity,
               SUM(CASE WHEN status IN ('open', 'acknowledged', 'in_progress')
                        THEN 1 ELSE 0 END) AS open_faults,
               SUM(CASE WHEN resolved_at IS NOT NULL THEN 1 ELSE 0 END) AS resolved,
               COALESCE(SUM(CASE WHEN resolved_at IS NOT NULL
                    THEN CAST((julianday(resolved_at) - julianday(reported_at))
                         * 1440 AS INTEGER) ELSE 0 END), 0) AS resolve_minutes
        FROM faults GROUP BY severity
        ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1
                 WHEN 'medium' THEN 2 ELSE 3 END
        """,
    )
    for row in rows:
        resolved = int(row["resolved"])  # type: ignore[arg-type]
        minutes = int(row["resolve_minutes"])  # type: ignore[arg-type]
        row["mttr_minutes_milli"] = average_milli(minutes, resolved) if resolved else 0
    return rows


def top_customers(
    conn: sqlite3.Connection, period_start: date, period_end: date, limit: int = 10
) -> list[Record]:
    if limit < 1 or limit > 1000:
        raise ValidationError("limit must be between 1 and 1000", code="bad_limit")
    first, last = period_bounds(period_start, period_end)
    return query_rows(
        conn,
        """
        SELECT cu.id AS customer_id, cu.name AS name, cu.email AS email,
               COUNT(s.id) AS sessions, SUM(s.energy_mwh) AS energy_mwh,
               SUM(s.amount_cents) AS spend_cents
        FROM customers cu
        JOIN sessions s ON s.customer_id = cu.id AND s.status = 'completed'
             AND s.ended_at >= ? AND s.ended_at < ?
        GROUP BY cu.id, cu.name, cu.email
        ORDER BY spend_cents DESC, cu.id LIMIT ?
        """,
        (first, last, limit),
    )


def roaming_summary(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> list[Record]:
    first, last = period_bounds(period_start, period_end)
    return query_rows(
        conn,
        """
        SELECT rp.id AS partner_id, rp.code AS partner_code, rp.name AS partner_name,
               COUNT(s.id) AS sessions,
               COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,
               COALESCE(SUM(s.amount_cents), 0) AS gross_cents
        FROM roaming_partners rp
        LEFT JOIN sessions s ON s.roaming_partner_id = rp.id
             AND s.status = 'completed' AND s.ended_at >= ? AND s.ended_at < ?
        GROUP BY rp.id, rp.code, rp.name
        ORDER BY gross_cents DESC, rp.id
        """,
        (first, last),
    )


def overdue_invoices(conn: sqlite3.Connection, today: date) -> list[Record]:
    return query_rows(
        conn,
        """
        SELECT i.id AS invoice_id, i.customer_id AS customer_id, cu.name AS customer,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.total_cents - i.paid_cents AS outstanding_cents, i.due_on AS due_on,
               CAST(julianday(?) - julianday(i.due_on) AS INTEGER) AS days_overdue
        FROM invoices i JOIN customers cu ON cu.id = i.customer_id
        WHERE i.status IN ('issued', 'overdue') AND i.due_on IS NOT NULL
          AND i.due_on < ? AND i.paid_cents < i.total_cents
        ORDER BY i.due_on, i.id
        """,
        (today.isoformat(), today.isoformat()),
    )


def maintenance_due(conn: sqlite3.Connection, today: date, horizon_days: int = 30) -> list[Record]:
    return query_rows(
        conn,
        """
        SELECT j.id AS job_id, j.charge_point_id AS charge_point_id,
               cp.serial AS serial, j.title AS title, j.status AS status,
               j.scheduled_for AS scheduled_for, j.technician AS technician,
               j.estimated_cost_cents AS estimated_cost_cents
        FROM maintenance_jobs j
        JOIN charge_points cp ON cp.id = j.charge_point_id
        WHERE j.status IN ('scheduled', 'in_progress')
          AND j.scheduled_for <= date(?, '+' || ? || ' days')
        ORDER BY j.scheduled_for, j.id
        """,
        (today.isoformat(), horizon_days),
    )


def charge_point_health(conn: sqlite3.Connection) -> list[Record]:
    """Per-charge-point connector and open-fault counts in one query."""
    return query_rows(
        conn,
        """
        SELECT cp.id AS charge_point_id, cp.serial AS serial, cp.status AS status,
               cp.firmware_version AS firmware_version,
               COUNT(DISTINCT c.id) AS connectors,
               SUM(CASE WHEN c.status = 'available' THEN 1 ELSE 0 END)
                   AS available_connectors,
               (SELECT COUNT(*) FROM faults f WHERE f.charge_point_id = cp.id
                 AND f.status IN ('open', 'acknowledged', 'in_progress'))
                   AS open_faults,
               (SELECT COUNT(*) FROM sessions s JOIN connectors sc
                  ON sc.id = s.connector_id
                 WHERE sc.charge_point_id = cp.id AND s.status = 'active')
                   AS active_sessions
        FROM charge_points cp
        LEFT JOIN connectors c ON c.charge_point_id = cp.id
        GROUP BY cp.id, cp.serial, cp.status, cp.firmware_version
        ORDER BY cp.id
        """,
    )


def reservation_outcomes(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> list[Record]:
    first, last = period_bounds(period_start, period_end)
    return query_rows(
        conn,
        """
        SELECT status, COUNT(*) AS reservations,
               COALESCE(SUM(hold_fee_cents), 0) AS hold_fees_cents
        FROM reservations
        WHERE starts_at >= ? AND starts_at < ?
        GROUP BY status ORDER BY status
        """,
        (first, last),
    )


def settlement_totals(conn: sqlite3.Connection) -> list[Record]:
    return query_rows(
        conn,
        """
        SELECT status, COUNT(*) AS settlements,
               COALESCE(SUM(gross_cents), 0) AS gross_cents,
               COALESCE(SUM(commission_cents), 0) AS commission_cents,
               COALESCE(SUM(net_cents), 0) AS net_cents
        FROM settlements GROUP BY status ORDER BY status
        """,
    )
