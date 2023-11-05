"""Connector outcome read models by plug and period."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def outcome_mix(conn: sqlite3.Connection, outcome_start: date,
                outcome_end: date, *, limit: int = 20) -> Record:
    """Session outcomes per connector in a period.

    Completion share divides completed by decided sessions
    (completed, cancelled and faulted); active sessions are named
    beside the rate. Idle plugs with no sessions still appear, so
    a connector nobody can use is not hidden by its own silence.
    """
    validate_limit(limit, maximum=383)
    outcome_window = period_bounds(outcome_start, outcome_end)
    outcome_source = conn.execute(
        "SELECT op.id AS connector_id, op.label AS label, op.standard AS standard,"
        " op.status AS plug_status, ocp.serial AS charge_point_serial,"
        " os.code AS site_code, COUNT(ose.id) AS sessions,"
        " COALESCE(SUM(ose.status = 'completed'), 0) AS completed_sessions,"
        " COALESCE(SUM(ose.status = 'cancelled'), 0) AS cancelled_sessions,"
        " COALESCE(SUM(ose.status = 'faulted'), 0) AS faulted_sessions,"
        " COALESCE(SUM(ose.status = 'active'), 0) AS active_sessions,"
        " COALESCE(SUM(CASE WHEN ose.status = 'completed' THEN ose.energy_mwh"
        " ELSE 0 END), 0) AS energy_mwh,"
        " COALESCE(SUM(CASE WHEN ose.status = 'completed' THEN ose.amount_cents"
        " ELSE 0 END), 0) AS revenue_cents,"
        " COALESCE(SUM(ose.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT ose.customer_id) AS customers"
        " FROM connectors op"
        " JOIN charge_points ocp ON ocp.id = op.charge_point_id"
        " JOIN sites os ON os.id = ocp.site_id"
        " LEFT JOIN sessions ose ON ose.connector_id = op.id"
        " AND ose.started_at >= ? AND ose.started_at < ?"
        " GROUP BY op.id, op.label, op.standard, op.status, ocp.serial, os.code"
        " ORDER BY faulted_sessions DESC, sessions DESC, op.id",
        outcome_window).fetchall()
    outcome_rows: list[Record] = []
    for outcome_row in outcome_source[:limit]:
        outcome_entry = typed_row(
            outcome_row, ints=("connector_id", "sessions", "completed_sessions",
                               "cancelled_sessions", "faulted_sessions",
                               "active_sessions", "energy_mwh", "revenue_cents",
                               "idle_minutes", "customers"),
            strs=("label", "standard", "plug_status", "charge_point_serial", "site_code"))
        decided_outcome = (as_int(outcome_entry, "completed_sessions")
                           + as_int(outcome_entry, "cancelled_sessions")
                           + as_int(outcome_entry, "faulted_sessions"))
        outcome_entry["decided_sessions"] = decided_outcome
        outcome_entry["completion_permille"] = permille_of(
            as_int(outcome_entry, "completed_sessions"), decided_outcome)
        outcome_entry["average_energy_milli_mwh"] = (
            average_milli(as_int(outcome_entry, "energy_mwh"),
                          as_int(outcome_entry, "completed_sessions"))
            if as_int(outcome_entry, "completed_sessions") else 0)
        outcome_rows.append(outcome_entry)
    return {
        "period": period_pair(outcome_start, outcome_end),
        "connectors": outcome_rows, "connector_total": len(outcome_source),
        "truncated": len(outcome_source) > limit, "limit": limit,
        "sessions": sum(as_int(r, "sessions") for r in outcome_rows),
        "completed_sessions": sum(as_int(r, "completed_sessions") for r in outcome_rows),
        "idle_connectors": sum(1 for r in outcome_rows if as_int(r, "sessions") == 0),
    }
