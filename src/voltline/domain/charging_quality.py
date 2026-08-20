"""Charging quality: completion funnel, external ids, site energy, idle fees."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import count_by, period_pair, permille_of, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def completion_funnel(conn: sqlite3.Connection, funnel_start: date, funnel_end: date) -> Record:
    """Sessions started in period, by outcome and linkage.

    Completion share is completed over started. Linkage counts show
    how many started sessions carry a customer, vehicle, roaming
    partner, reservation or external id, so missing attribution is
    visible next to the outcomes it affects.
    """
    bounds = period_bounds(funnel_start, funnel_end)
    funnel_rows = conn.execute(
        "SELECT status, started_at, ended_at, energy_mwh, amount_cents,"
        " customer_id, vehicle_id, roaming_partner_id, reservation_id,"
        " external_id, invoice_id FROM sessions WHERE started_at >= ?"
        " AND started_at < ? ORDER BY id",
        bounds,
    ).fetchall()
    status_counts = count_by(
        (row["status"] for row in funnel_rows), ("active", "completed", "cancelled", "faulted")
    )
    started_total = len(funnel_rows)
    completed_rows = [row for row in funnel_rows if row["status"] == "completed"]
    duration_minutes = sum(
        int(
            (parse_ts(str(row["ended_at"])) - parse_ts(str(row["started_at"]))).total_seconds()
            // 60
        )
        for row in completed_rows
        if row["ended_at"]
    )
    linkage = {
        label: sum(1 for row in funnel_rows if row[column] is not None)
        for label, column in (
            ("with_customer", "customer_id"),
            ("with_vehicle", "vehicle_id"),
            ("with_roaming_partner", "roaming_partner_id"),
            ("with_reservation", "reservation_id"),
            ("with_external_id", "external_id"),
            ("with_invoice", "invoice_id"),
        )
    }
    return {
        "period": period_pair(funnel_start, funnel_end),
        "started": started_total,
        "status_counts": status_counts,
        "completion_permille": permille_of(status_counts["completed"], started_total),
        "faulted_permille": permille_of(status_counts["faulted"], started_total),
        "cancelled_permille": permille_of(status_counts["cancelled"], started_total),
        "still_active": status_counts["active"],
        "completed_energy_mwh": sum(int(r["energy_mwh"]) for r in completed_rows),
        "completed_revenue_cents": sum(int(r["amount_cents"]) for r in completed_rows),
        "average_completed_duration_milli_minutes": (
            average_milli(duration_minutes, len(completed_rows)) if completed_rows else 0
        ),
        "linkage": linkage,
        "linkage_permille": {
            label: permille_of(count, started_total) for label, count in linkage.items()
        },
        "basis": "sessions by started_at in period",
    }


def external_id_audit(
    conn: sqlite3.Connection, audit_start: date, audit_end: date, limit: int = 20
) -> Record:
    """External-id coverage and case-insensitive duplicates.

    Roaming sessions should always carry the partner's external id;
    exact duplicates are refused by the unique constraint, but ids
    differing only by case can coexist and confuse reconciliation,
    so those groups are named with their session ids.
    """
    validate_limit(limit, maximum=152)
    audit_bounds = period_bounds(audit_start, audit_end)
    audit_rows = conn.execute(
        "SELECT audit_session.id AS session_id, audit_session.external_id AS external_id,"
        " audit_session.roaming_partner_id AS partner_id,"
        " partner.name AS partner_name, audit_session.ended_at AS ended_at"
        " FROM sessions audit_session"
        " LEFT JOIN roaming_partners partner"
        " ON partner.id = audit_session.roaming_partner_id"
        " WHERE audit_session.status = 'completed'"
        " AND audit_session.ended_at >= ? AND audit_session.ended_at < ?"
        " ORDER BY audit_session.id",
        audit_bounds,
    ).fetchall()
    with_external = [row for row in audit_rows if row["external_id"]]
    partner_rows = [row for row in audit_rows if row["partner_id"]]
    partner_missing = [
        int(audit_row["session_id"]) for audit_row in partner_rows if not audit_row["external_id"]
    ]
    folded: dict[str, list[int]] = {}
    for audit_row in with_external:
        folded.setdefault(str(audit_row["external_id"]).lower(), []).append(
            int(audit_row["session_id"])
        )
    duplicate_groups = [
        {
            "folded_external_id": folded_id,
            "sessions": len(session_ids),
            "session_ids": sorted(session_ids),
        }
        for folded_id, session_ids in sorted(folded.items())
        if len(session_ids) > 1
    ]
    length_buckets = count_by(
        (
            "short"
            if len(str(row["external_id"])) < 4
            else "medium"
            if len(str(row["external_id"])) <= 16
            else "long"
            for row in with_external
        ),
        ("short", "medium", "long"),
    )
    total = len(audit_rows)
    return {
        "period": period_pair(audit_start, audit_end),
        "completed_sessions": total,
        "with_external_id": len(with_external),
        "missing_external_id": total - len(with_external),
        "external_coverage_permille": permille_of(len(with_external), total),
        "partner_sessions": len(partner_rows),
        "partner_missing_external_id": len(partner_missing),
        "partner_missing_session_ids": partner_missing[:limit],
        "case_duplicate_groups": duplicate_groups[:limit],
        "case_duplicate_group_count": len(duplicate_groups),
        "length_buckets": length_buckets,
        "clean": not partner_missing and not duplicate_groups,
        "limit": limit,
        "truncated": len(partner_missing) > limit or len(duplicate_groups) > limit,
        "basis": "completed sessions by ended_at; ids case-folded",
    }
