"""Roaming: partner authorisation and periodic settlement.

A roaming session is priced like any other session; settlement then
aggregates completed roaming sessions per partner and period, deducts
the partner commission in basis points, and moves through
draft -> issued -> paid (or disputed). Generating a settlement twice
for the same partner and period is refused by the unique constraint and
reported as a conflict, never silently duplicated.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.charging import start_session
from voltline.domain.common import as_int, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.money import bps_of
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import period_bounds

_SETTLEMENT_FLOW = {
    "issued": ("draft",),
    "paid": ("issued", "disputed"),
    "disputed": ("issued",),
    "cancelled": ("draft", "disputed"),
}


def authorize_roaming_session(
    conn: sqlite3.Connection,
    *,
    actor: str,
    partner_id: int,
    connector_id: int,
    tariff_id: int,
    start_meter_mwh: int,
    external_id: str,
    started_at: datetime | None = None,
) -> Record:
    """Start a session for a partner's driver, keyed by their external id."""
    if not external_id.strip():
        raise ValidationError("roaming sessions need an external id", code="missing_external_id")
    with transaction(conn):
        partner = load(conn, "roaming_partner", partner_id)
        require_status(partner, "roaming_partner", ("active",), "authorise roaming for")
        existing = conn.execute(
            "SELECT id FROM sessions WHERE external_id = ?", (external_id,)
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"external id {external_id!r} already used by session {existing['id']}",
                code="duplicate_external_id",
            )
        return start_session(
            conn,
            actor=actor,
            connector_id=connector_id,
            tariff_id=tariff_id,
            start_meter_mwh=start_meter_mwh,
            roaming_partner_id=partner_id,
            external_id=external_id,
            started_at=started_at,
        )


def settlement_preview(
    conn: sqlite3.Connection, partner_id: int, period_start: date, period_end: date
) -> Record:
    """Aggregate completed roaming sessions without writing anything."""
    partner = load(conn, "roaming_partner", partner_id)
    first, last = period_bounds(period_start, period_end)
    row = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(amount_cents), 0) AS gross,"
        " COALESCE(SUM(energy_mwh), 0) AS energy"
        " FROM sessions WHERE roaming_partner_id = ? AND status = 'completed'"
        " AND ended_at >= ? AND ended_at < ?",
        (partner_id, first, last),
    ).fetchone()
    gross = int(row["gross"])
    commission = bps_of(gross, as_int(partner, "commission_bps"))
    return {
        "roaming_partner_id": partner_id,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "session_count": int(row["n"]),
        "energy_mwh": int(row["energy"]),
        "gross_cents": gross,
        "commission_bps": as_int(partner, "commission_bps"),
        "commission_cents": commission,
        "net_cents": gross - commission,
    }


def generate_settlement(
    conn: sqlite3.Connection,
    *,
    actor: str,
    partner_id: int,
    period_start: date,
    period_end: date,
    due_days: int = 30,
) -> Record:
    if due_days < 0:
        raise ValidationError("due days must not be negative", code="negative_due")
    with transaction(conn):
        preview = settlement_preview(conn, partner_id, period_start, period_end)
        return create_record(
            conn,
            get_entity("settlement"),
            {
                "roaming_partner_id": partner_id,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "status": "draft",
                "gross_cents": preview["gross_cents"],
                "commission_cents": preview["commission_cents"],
                "net_cents": preview["net_cents"],
                "session_count": preview["session_count"],
                "due_on": (period_end + timedelta(days=due_days)).isoformat(),
            },
            actor=actor,
            allow_protected=True,
        )


def set_settlement_status(
    conn: sqlite3.Connection, settlement_id: int, target: str, *, actor: str
) -> Record:
    if target not in _SETTLEMENT_FLOW:
        raise ValidationError(f"unknown settlement target {target!r}", code="bad_target")
    with transaction(conn):
        settlement = load(conn, "settlement", settlement_id)
        require_status(settlement, "settlement", _SETTLEMENT_FLOW[target], f"mark {target}")
        return update_record(
            conn, get_entity("settlement"), settlement_id, {"status": target}, actor=actor
        )
