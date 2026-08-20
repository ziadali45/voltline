"""Roaming quality: settlement readiness and partner growth."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, period_pair, totals_of, validate_limit
from voltline.money import bps_of, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def settlement_readiness(
    conn: sqlite3.Connection, partner_id: int, ready_start: date, ready_end: date
) -> Record:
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
        " AND ended_at < ? ORDER BY ended_at, id",
        (partner_id, *bounds),
    ).fetchall()
    gross = sum(int(row["amount_cents"]) for row in ready_rows)
    commission_bps = as_int(ready_partner, "commission_bps")
    commission = bps_of(gross, commission_bps)
    missing_external = [
        int(ready_row["id"]) for ready_row in ready_rows if not ready_row["external_id"]
    ]
    existing = conn.execute(
        "SELECT id, status, period_start, period_end FROM settlements"
        " WHERE roaming_partner_id = ? AND status != 'cancelled'"
        " AND period_start <= ? AND period_end >= ? ORDER BY id",
        (partner_id, ready_end.isoformat(), ready_start.isoformat()),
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
        "roaming_partner_id": partner_id,
        "partner_name": ready_partner["name"],
        "partner_code": ready_partner["code"],
        "partner_status": ready_partner["status"],
        "settlement_currency": ready_partner["settlement_currency"],
        "period": period_pair(ready_start, ready_end),
        "sessions": len(ready_rows),
        "energy_mwh": sum(int(row["energy_mwh"]) for row in ready_rows),
        "gross_cents": gross,
        "commission_bps": commission_bps,
        "commission_cents": commission,
        "net_cents": gross - commission,
        "missing_external_session_ids": missing_external,
        "oldest_ended_at": ready_rows[0]["ended_at"] if ready_rows else None,
        "newest_ended_at": ready_rows[-1]["ended_at"] if ready_rows else None,
        "existing_settlements": [
            {
                "settlement_id": row["id"],
                "status": row["status"],
                "period_start": row["period_start"],
                "period_end": row["period_end"],
            }
            for row in existing
        ],
        "blockers": blockers,
        "ready": not blockers,
        "basis": "completed sessions by ended_at at current commission",
    }


def partner_growth(
    conn: sqlite3.Connection, growth_start: date, growth_end: date, limit: int = 20
) -> Record:
    """Partner sessions and gross versus the previous equal period.

    The previous window is the same number of days immediately
    before the period. Growth is gross change over previous gross;
    partners with no previous gross are classified new or dormant
    rather than given a fabricated percentage.
    """
    validate_limit(limit, maximum=133)
    period_days = (growth_end - growth_start).days + 1
    previous_end = growth_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=period_days - 1)
    current_bounds = period_bounds(growth_start, growth_end)
    previous_bounds = period_bounds(previous_start, previous_end)
    growth_rows = conn.execute(
        "SELECT partner.id AS partner_id, partner.name AS partner_name,"
        " partner.code AS partner_code, partner.status AS partner_status,"
        " growth_session.ended_at AS ended_at,"
        " growth_session.amount_cents AS amount_cents,"
        " growth_session.energy_mwh AS energy_mwh"
        " FROM roaming_partners partner"
        " LEFT JOIN sessions growth_session"
        " ON growth_session.roaming_partner_id = partner.id"
        " AND growth_session.status = 'completed'"
        " AND growth_session.ended_at >= ? AND growth_session.ended_at < ?"
        " ORDER BY partner.id, growth_session.id",
        (previous_bounds[0], current_bounds[1]),
    ).fetchall()
    partners: dict[int, Record] = {}
    for growth_row in growth_rows:
        partner_id = int(growth_row["partner_id"])
        entry = partners.setdefault(
            partner_id,
            {
                "roaming_partner_id": partner_id,
                "partner_name": growth_row["partner_name"],
                "partner_code": growth_row["partner_code"],
                "partner_status": growth_row["partner_status"],
                "current_sessions": 0,
                "current_gross_cents": 0,
                "current_energy_mwh": 0,
                "previous_sessions": 0,
                "previous_gross_cents": 0,
                "previous_energy_mwh": 0,
            },
        )
        if growth_row["ended_at"] is None:
            continue  # partner with no sessions in either window
        prefix = "current" if str(growth_row["ended_at"]) >= current_bounds[0] else "previous"
        entry[f"{prefix}_sessions"] = as_int(entry, f"{prefix}_sessions") + 1
        entry[f"{prefix}_gross_cents"] = as_int(entry, f"{prefix}_gross_cents") + int(
            growth_row["amount_cents"]
        )
        entry[f"{prefix}_energy_mwh"] = as_int(entry, f"{prefix}_energy_mwh") + int(
            growth_row["energy_mwh"]
        )
    growth_ordered: list[Record] = []
    for growth_entry in partners.values():
        current_gross = as_int(growth_entry, "current_gross_cents")
        previous_gross = as_int(growth_entry, "previous_gross_cents")
        if previous_gross == 0 and current_gross > 0:
            classification, growth_permille = "new", None
        elif current_gross == 0 and previous_gross > 0:
            classification = "dormant"
            growth_permille = -1000
        elif previous_gross == 0:
            classification, growth_permille = "inactive", None
        else:
            growth_permille = round_ratio((current_gross - previous_gross) * 1000, previous_gross)
            classification = (
                "growing"
                if current_gross > previous_gross
                else "shrinking"
                if current_gross < previous_gross
                else "flat"
            )
        growth_ordered.append(
            {
                **growth_entry,
                "gross_delta_cents": current_gross - previous_gross,
                "growth_permille": growth_permille,
                "classification": classification,
            }
        )
    growth_ordered.sort(
        key=lambda growth_entry: (
            -as_int(growth_entry, "current_gross_cents"),
            as_int(growth_entry, "roaming_partner_id"),
        )
    )
    return {
        "period": period_pair(growth_start, growth_end),
        "previous_period": period_pair(previous_start, previous_end),
        "period_days": period_days,
        "partners": growth_ordered[:limit],
        "partner_count": len(growth_ordered),
        "classification_counts": {
            label: sum(
                1 for growth_entry in growth_ordered if growth_entry["classification"] == label
            )
            for label in ("new", "growing", "flat", "shrinking", "dormant", "inactive")
        },
        **totals_of(growth_ordered, ("current_gross_cents", "previous_gross_cents")),
        "limit": limit,
        "truncated": len(growth_ordered) > limit,
        "basis": "completed roaming sessions by ended_at, equal windows",
    }
