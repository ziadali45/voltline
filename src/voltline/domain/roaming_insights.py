"""Roaming read models: partner scorecards and settlement checks.

Settlement money is recomputed from completed sessions exactly; a
stored row that no longer matches is diffed, never quietly corrected.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.domain.roaming import settlement_preview
from voltline.money import average_milli, bps_of, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_date, period_bounds


def partner_scorecard(conn: sqlite3.Connection, partner_id: int,
                      period_start: date, period_end: date) -> Record:
    """One partner's period: outcomes, money, share of network gross.

    Counted by start date; money/energy count completed sessions only,
    commission at the partner's current basis points.
    """
    subject = load(conn, "roaming_partner", partner_id)
    started_bounds = period_bounds(period_start, period_end)
    row = conn.execute(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(status = 'active'), 0) AS active,"
        " COALESCE(SUM(status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(CASE WHEN status = 'completed' THEN energy_mwh"
        "   ELSE 0 END), 0) AS energy,"
        " COALESCE(SUM(CASE WHEN status = 'completed' THEN amount_cents"
        "   ELSE 0 END), 0) AS gross,"
        " COALESCE(SUM(CASE WHEN status = 'completed' THEN tax_cents"
        "   ELSE 0 END), 0) AS tax,"
        " COUNT(DISTINCT connector_id) AS connectors,"
        " MIN(started_at) AS first_started, MAX(started_at) AS last_started"
        " FROM sessions WHERE roaming_partner_id = ?"
        " AND started_at >= ? AND started_at < ?",
        (partner_id, *started_bounds)).fetchone()
    sites = conn.execute(
        "SELECT COUNT(DISTINCT cp.site_id) AS sites FROM sessions s"
        " JOIN connectors c ON c.id = s.connector_id JOIN charge_points cp"
        " ON cp.id = c.charge_point_id WHERE s.roaming_partner_id = ?"
        " AND s.started_at >= ? AND s.started_at < ?",
        (partner_id, *started_bounds)).fetchone()
    network = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS gross FROM sessions"
        " WHERE status = 'completed' AND started_at >= ? AND started_at < ?",
        started_bounds).fetchone()
    gross, done = int(row["gross"]), int(row["completed"])
    bps = as_int(subject, "commission_bps")
    commission = bps_of(gross, bps)
    network_gross = int(network["gross"])
    return {
        "roaming_partner_id": partner_id, "partner_code": subject["code"],
        "partner_status": subject["status"],
        "period": period_pair(period_start, period_end), "completed": done,
        "sessions_started": int(row["total"]),
        "active": int(row["active"]), "faulted": int(row["faulted"]),
        "cancelled": int(row["cancelled"]), "energy_mwh": int(row["energy"]),
        "tax_cents": int(row["tax"]),
        "commission_bps": bps, "commission_cents": commission,
        "net_cents": gross - commission, "gross_cents": gross,
        "average_amount_milli_cents": average_milli(gross, done) if done else 0,
        "average_energy_milli_mwh": (
            average_milli(int(row["energy"]), done) if done else 0),
        "network_gross_cents": network_gross,
        "share_of_network_permille": (
            round_ratio(gross * 1000, network_gross) if network_gross else 0),
        "connectors_used": int(row["connectors"]),
        "sites_used": int(sites["sites"]),
        "first_started_at": row["first_started"],
        "last_started_at": row["last_started"],
    }
