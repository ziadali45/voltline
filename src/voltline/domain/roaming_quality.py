"""Roaming quality: settlement readiness and partner growth."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, period_pair, validate_limit
from voltline.money import bps_of, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def settlement_readiness(conn: sqlite3.Connection, partner_id: int,
                         ready_start: date, ready_end: date) -> Record:
    """Whether a partner period can be settled cleanly, and why not.

    Ready needs an active partner, at least one completed session,
    an external id on every session and no overlapping live
    settlement. Money is previewed at the partner's current
    commission, exactly as settlement generation would compute it.
    """
    ready_partner = load(conn, "roaming_partner", partner_id)
    bounds = period_bounds(ready_start, ready_end)
    ready_rows = conn.execute(
        "SELECT id, external_id, energy_mwh, amount_cents, ended_at FROM sessions"
        " WHERE roaming_partner_id = ? AND status = 'completed' AND ended_at >= ?"
        " AND ended_at < ? ORDER BY ended_at, id", (partner_id, *bounds)).fetchall()
    gross = sum(int(row["amount_cents"]) for row in ready_rows)
    commission_bps = as_int(ready_partner, "commission_bps")
    commission = bps_of(gross, commission_bps)
    missing_external = [int(ready_row["id"]) for ready_row in ready_rows
                        if not ready_row["external_id"]]
    existing = conn.execute(
        "SELECT id, status, period_start, period_end FROM settlements"
        " WHERE roaming_partner_id = ? AND status != 'cancelled'"
        " AND period_start <= ? AND period_end >= ? ORDER BY id",
        (partner_id, ready_end.isoformat(), ready_start.isoformat())
    ).fetchall()
    blockers: list[str] = []
    if ready_partner["status"] != "active":
        blockers.append("partner_not_active")
    if not ready_rows:
        blockers.append("no_completed_sessions")
    if missing_external:
        blockers.append("missing_external_ids")
    if existing:
        blockers.append("existing_settlement")
    return {
        "roaming_partner_id": partner_id, "partner_name": ready_partner["name"],
        "partner_code": ready_partner["code"],
        "partner_status": ready_partner["status"],
        "settlement_currency": ready_partner["settlement_currency"],
        "period": period_pair(ready_start, ready_end),
        "sessions": len(ready_rows),
        "energy_mwh": sum(int(row["energy_mwh"]) for row in ready_rows),
        "gross_cents": gross, "commission_bps": commission_bps,
        "commission_cents": commission, "net_cents": gross - commission,
        "missing_external_session_ids": missing_external,
        "oldest_ended_at": ready_rows[0]["ended_at"] if ready_rows else None,
        "newest_ended_at": ready_rows[-1]["ended_at"] if ready_rows else None,
        "existing_settlements": [{
            "settlement_id": row["id"], "status": row["status"],
            "period_start": row["period_start"],
            "period_end": row["period_end"]} for row in existing],
        "blockers": blockers, "ready": not blockers,
        "basis": "completed sessions by ended_at at current commission",
    }
