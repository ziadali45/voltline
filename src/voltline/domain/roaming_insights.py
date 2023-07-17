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


def settlement_reconcile(conn: sqlite3.Connection, settlement_id: int) -> Record:
    """Recompute a settlement from its sessions and diff every amount.

    A mismatch means sessions landed in the period after generation,
    or the partner commission changed; either way the stored row is
    left untouched and the difference is the answer.
    """
    audited = load(conn, "settlement", settlement_id)
    partner_id = as_int(audited, "roaming_partner_id")
    preview = settlement_preview(
        conn, partner_id, parse_date(str(audited["period_start"])),
        parse_date(str(audited["period_end"])))
    stored = {"gross_cents": as_int(audited, "gross_cents"),
              "commission_cents": as_int(audited, "commission_cents"),
              "net_cents": as_int(audited, "net_cents"),
              "session_count": as_int(audited, "session_count")}
    recomputed = {"gross_cents": as_int(preview, "gross_cents"),
                  "commission_cents": as_int(preview, "commission_cents"),
                  "net_cents": as_int(preview, "net_cents"),
                  "session_count": as_int(preview, "session_count")}
    differences = {key: recomputed[key] - stored[key] for key in stored}
    return {
        "settlement_id": settlement_id, "roaming_partner_id": partner_id,
        "status": audited["status"],
        "period": [audited["period_start"], audited["period_end"]],
        "stored_arithmetic_ok": (
            stored["gross_cents"] - stored["commission_cents"]
            == stored["net_cents"]),
        "stored": stored, "recomputed": recomputed,
        "differences": differences, "matches": not any(differences.values()),
        "energy_mwh": as_int(preview, "energy_mwh"),
        "commission_bps": as_int(preview, "commission_bps"),
    }


def simulate_commission(conn: sqlite3.Connection, partner_id: int,
                        start: date, end: date,
                        commission_bps: int) -> Record:
    """What a period would settle at under a different commission.

    The alternative rate is validated as basis points (0..10000) and
    applied to the same completed-session gross; nothing is written
    and the partner record keeps its current rate.
    """
    projected = settlement_preview(conn, partner_id, start, end)
    gross = as_int(projected, "gross_cents")
    simulated = bps_of(gross, commission_bps)
    current = as_int(projected, "commission_cents")
    return {
        "roaming_partner_id": partner_id, "period": period_pair(start, end),
        "session_count": as_int(projected, "session_count"), "gross_cents": gross,
        "energy_mwh": as_int(projected, "energy_mwh"),
        "current_bps": as_int(projected, "commission_bps"),
        "current_commission_cents": current,
        "current_net_cents": gross - current,
        "simulated_bps": commission_bps,
        "simulated_commission_cents": simulated,
        "simulated_net_cents": gross - simulated,
        "commission_delta_cents": simulated - current,
        "net_delta_cents": current - simulated,
    }


_AGING_BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90", "no_due_date")


def _aging_bucket(days_overdue: int | None) -> str:
    if days_overdue is None:
        return "no_due_date"
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "1_30"
    if days_overdue <= 60:
        return "31_60"
    if days_overdue <= 90:
        return "61_90"
    return "over_90"


def settlement_aging(conn: sqlite3.Connection, today: date) -> Record:
    """Issued/disputed settlements bucketed by days past their due date.

    Drafts are not yet owed; every open settlement id is listed in its
    bucket, so the report never truncates silently.
    """
    rows = conn.execute(
        "SELECT id, roaming_partner_id, status, due_on, gross_cents,"
        " commission_cents, net_cents FROM settlements"
        " WHERE status IN ('issued', 'disputed') ORDER BY due_on, id").fetchall()
    counts = dict.fromkeys(_AGING_BUCKETS, 0)
    gross_by = dict.fromkeys(_AGING_BUCKETS, 0)
    net_by = dict.fromkeys(_AGING_BUCKETS, 0)
    ids_by: dict[str, list[int]] = {label: [] for label in _AGING_BUCKETS}
    overdue_count = overdue_net = 0
    oldest_due: str | None = None
    for row in rows:
        due = parse_date(str(row["due_on"])) if row["due_on"] else None
        days = (today - due).days if due else None
        label = _aging_bucket(days)
        counts[label] += 1
        gross_by[label] += int(row["gross_cents"])
        net_by[label] += int(row["net_cents"])
        ids_by[label].append(int(row["id"]))
        if days is not None and days > 0:
            overdue_count += 1
            overdue_net += int(row["net_cents"])
            oldest_due = str(row["due_on"]) if oldest_due is None else min(
                oldest_due, str(row["due_on"]))
    return {
        "as_of": today.isoformat(), "open_settlements": len(rows),
        "overdue_settlements": overdue_count,
        "overdue_net_cents": overdue_net, "oldest_due_on": oldest_due,
        "buckets": [{"bucket": label, "settlements": counts[label],
                     "gross_cents": gross_by[label],
                     "net_cents": net_by[label],
                     "settlement_ids": ids_by[label]}
                    for label in _AGING_BUCKETS],
    }


def partner_site_mix(
        conn: sqlite3.Connection, partner_id: int, period_start: date,
        period_end: date) -> Record:
    """Where a partner's completed charging happened, site by site.

    Shares are permille of the partner's own period gross, rounded
    half-up exactly; sites with no completed partner session in the
    period do not appear.
    """
    host = load(conn, "roaming_partner", partner_id)
    site_rows = [dict(row) for row in conn.execute(
        "SELECT si.id AS site_id, si.code AS site_code, si.name AS site_name,"
        " COUNT(s.id) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(s.tax_cents), 0) AS tax_cents,"
        " COUNT(DISTINCT s.connector_id) AS connectors,"
        " MIN(s.ended_at) AS first_ended_at, MAX(s.ended_at) AS last_ended_at"
        " FROM sessions s JOIN connectors c ON c.id = s.connector_id"
        " JOIN charge_points point ON point.id = c.charge_point_id"
        " JOIN sites si ON si.id = point.site_id WHERE s.status = 'completed'"
        " AND s.roaming_partner_id = ? AND s.ended_at >= ?"
        " AND s.ended_at < ? GROUP BY si.id, si.code, si.name"
        " ORDER BY gross_cents DESC, si.id",
        (partner_id, *period_bounds(period_start, period_end))).fetchall()]
    total_gross = sum(as_int(row, "gross_cents") for row in site_rows)
    for site_row in site_rows:
        site_sessions = as_int(site_row, "sessions")
        site_row["share_permille"] = (
            round_ratio(as_int(site_row, "gross_cents") * 1000, total_gross)
            if total_gross else 0)
        site_row["average_amount_milli_cents"] = average_milli(
            as_int(site_row, "gross_cents"), site_sessions)
    return {
        "roaming_partner_id": partner_id, "partner_code": host["code"],
        "period": period_pair(period_start, period_end), "sites": site_rows,
        "sessions": sum(as_int(row, "sessions") for row in site_rows),
        "energy_mwh": sum(as_int(row, "energy_mwh") for row in site_rows),
        "gross_cents": total_gross,
    }


def settlement_dispute_pack(conn: sqlite3.Connection, settlement_id: int,
                            limit: int = 100) -> Record:
    """The evidence behind a settlement: totals plus its sessions.

    The list is capped by ``limit`` but the true total and truncation
    are always stated, never silently shortened.
    """
    validate_limit(limit, 1000)
    disputed = load(conn, "settlement", settlement_id)
    owner_id = as_int(disputed, "roaming_partner_id")
    owner = load(conn, "roaming_partner", owner_id)
    bounds = period_bounds(parse_date(str(disputed["period_start"])),
                           parse_date(str(disputed["period_end"])))
    totals = conn.execute(
        "SELECT COUNT(*) AS sessions, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(tax_cents), 0) AS tax_cents FROM sessions"
        " WHERE roaming_partner_id = ? AND status = 'completed' AND ended_at >= ?"
        " AND ended_at < ?", (owner_id, *bounds)).fetchone()
    sessions = [dict(row) for row in conn.execute(
        "SELECT id, external_id, connector_id, tariff_id, started_at, ended_at,"
        " energy_mwh, amount_cents, tax_cents, idle_minutes FROM sessions"
        " WHERE roaming_partner_id = ? AND status = 'completed'"
        " AND ended_at >= ? AND ended_at < ? ORDER BY ended_at, id LIMIT ?",
        (owner_id, *bounds, limit)).fetchall()]
    session_total = int(totals["sessions"])
    return {
        "settlement": {
            "id": settlement_id, "status": disputed["status"],
            "period": [disputed["period_start"], disputed["period_end"]],
            "due_on": disputed["due_on"],
            "gross_cents": as_int(disputed, "gross_cents"),
            "commission_cents": as_int(disputed, "commission_cents"),
            "net_cents": as_int(disputed, "net_cents"),
            "session_count": as_int(disputed, "session_count"),
        },
        "partner": {
            "id": owner_id, "code": owner["code"], "name": owner["name"],
            "status": owner["status"],
            "commission_bps": as_int(owner, "commission_bps"),
            "settlement_currency": owner["settlement_currency"],
        },
        "session_totals": {
            "sessions": session_total, "energy_mwh": int(totals["energy_mwh"]),
            "gross_cents": int(totals["gross_cents"]),
            "tax_cents": int(totals["tax_cents"]),
        },
        "gross_difference_cents": (
            int(totals["gross_cents"]) - as_int(disputed, "gross_cents")),
        "count_difference": session_total - as_int(disputed, "session_count"),
        "sessions": sessions, "sessions_returned": len(sessions),
        "sessions_total": session_total,
        "truncated": session_total > len(sessions), "limit": limit,
    }
