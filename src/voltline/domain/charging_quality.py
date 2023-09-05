"""Charging quality: completion funnel, external ids, site energy, idle fees."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, count_by, period_pair, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def completion_funnel(conn: sqlite3.Connection, funnel_start: date,
                      funnel_end: date) -> Record:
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
        " AND started_at < ? ORDER BY id", bounds).fetchall()
    status_counts = count_by(
        (row["status"] for row in funnel_rows),
        ("active", "completed", "cancelled", "faulted"))
    started_total = len(funnel_rows)
    completed_rows = [row for row in funnel_rows
                      if row["status"] == "completed"]
    duration_minutes = sum(
        int((parse_ts(str(row["ended_at"]))
             - parse_ts(str(row["started_at"]))).total_seconds() // 60)
        for row in completed_rows if row["ended_at"])
    linkage = {
        label: sum(1 for row in funnel_rows if row[column] is not None)
        for label, column in (
            ("with_customer", "customer_id"), ("with_vehicle", "vehicle_id"),
            ("with_roaming_partner", "roaming_partner_id"),
            ("with_reservation", "reservation_id"),
            ("with_external_id", "external_id"),
            ("with_invoice", "invoice_id"))}
    return {
        "period": period_pair(funnel_start, funnel_end),
        "started": started_total, "status_counts": status_counts,
        "completion_permille": permille_of(status_counts["completed"], started_total),
        "faulted_permille": permille_of(status_counts["faulted"], started_total),
        "cancelled_permille": permille_of(status_counts["cancelled"], started_total),
        "still_active": status_counts["active"],
        "completed_energy_mwh": sum(int(r["energy_mwh"]) for r in completed_rows),
        "completed_revenue_cents": sum(int(r["amount_cents"]) for r in completed_rows),
        "average_completed_duration_milli_minutes": (
            average_milli(duration_minutes, len(completed_rows))
            if completed_rows else 0),
        "linkage": linkage,
        "linkage_permille": {label: permille_of(count, started_total)
                             for label, count in linkage.items()},
        "basis": "sessions by started_at in period",
    }
