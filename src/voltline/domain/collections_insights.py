"""Collections read models: invoice detail and dunning plan.

Split from invoice_insights: aging and previews describe open
invoices, while detail and dunning are the collections workflow
operators run against overdue accounts."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.store import Record

_DUNNING_STAGES = ((7, "reminder_1"), (30, "reminder_2"), (60, "escalation"), (None, "collections"))


def invoice_detail(conn: sqlite3.Connection, invoice_id: int, limit: int = 100) -> Record:
    """One invoice with the sessions it claims and payments against it.

    Session rows are capped by ``limit`` with the true total and
    truncation stated; payment rows are listed in full.
    """
    validate_limit(limit, maximum=1000)
    detailed = load(conn, "invoice", invoice_id)
    customer = load(conn, "customer", as_int(detailed, "customer_id"))
    totals = conn.execute(
        "SELECT COUNT(*) AS claimed, COALESCE(SUM(energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(tax_cents), 0) AS claimed_tax FROM sessions"
        " WHERE invoice_id = ?",
        (invoice_id,),
    ).fetchone()
    claimed = [
        dict(row)
        for row in conn.execute(
            "SELECT id, connector_id, tariff_id, started_at, ended_at, energy_mwh,"
            " amount_cents, tax_cents, idle_minutes FROM sessions"
            " WHERE invoice_id = ? ORDER BY ended_at, id LIMIT ?",
            (invoice_id, limit),
        ).fetchall()
    ]
    payments = [
        dict(row)
        for row in conn.execute(
            "SELECT id, amount_cents, method, status, reference, received_at"
            " FROM payments WHERE invoice_id = ? ORDER BY received_at, id",
            (invoice_id,),
        ).fetchall()
    ]
    total, paid = as_int(detailed, "total_cents"), as_int(detailed, "paid_cents")
    claimed_total = int(totals["claimed"])
    return {
        "invoice": {
            "id": invoice_id,
            "status": detailed["status"],
            "period": [detailed["period_start"], detailed["period_end"]],
            "due_on": detailed["due_on"],
            "subtotal_cents": as_int(detailed, "subtotal_cents"),
            "tax_bps": as_int(detailed, "tax_bps"),
            "tax_cents": as_int(detailed, "tax_cents"),
            "total_cents": total,
            "paid_cents": paid,
            "outstanding_cents": total - paid,
            "paid_permille": permille_of(paid, total),
        },
        "customer": {
            "id": as_int(customer, "id"),
            "name": customer["name"],
            "email": customer["email"],
            "status": customer["status"],
        },
        "claimed_totals": {
            "sessions": claimed_total,
            "energy_mwh": int(totals["energy_mwh"]),
            "amount_cents": int(totals["amount_cents"]),
            "tax_cents": int(totals["claimed_tax"]),
        },
        "sessions": claimed,
        "sessions_returned": len(claimed),
        "sessions_total": claimed_total,
        "limit": limit,
        "truncated": claimed_total > len(claimed),
        "payments": payments,
        "payments_completed_cents": sum(
            int(row["amount_cents"]) for row in payments if row["status"] == "completed"
        ),
    }


def _dunning_stage(days_overdue: int) -> str:
    for ceiling, stage in _DUNNING_STAGES:
        if ceiling is None or days_overdue <= ceiling:
            return stage
    raise AssertionError("unreachable: final stage has no ceiling")


def dunning_plan(conn: sqlite3.Connection, today: date, grace_days: int = 3) -> Record:
    """Overdue invoices past grace, grouped into per-customer actions.

    Stage follows the customer's oldest invoice: reminder within a
    week, second reminder within a month, escalation within two
    months, collections beyond. Nothing is sent; this is the plan.
    """
    if grace_days < 0:
        raise ValidationError("grace days must not be negative", code="bad_grace")
    cutoff = (today - timedelta(days=grace_days)).isoformat()
    rows = conn.execute(
        "SELECT i.id AS invoice_id, i.customer_id AS customer_id,"
        " cu.name AS customer_name, cu.email AS customer_email,"
        " i.due_on AS due_on, i.total_cents - i.paid_cents AS outstanding_cents,"
        " CAST(julianday(?) - julianday(i.due_on) AS INTEGER) AS days_overdue"
        " FROM invoices i JOIN customers cu ON cu.id = i.customer_id"
        " WHERE i.status IN ('issued', 'overdue') AND i.due_on IS NOT NULL"
        " AND i.due_on < ?"
        " AND i.paid_cents < i.total_cents ORDER BY i.customer_id, i.due_on, i.id",
        (today.isoformat(), cutoff),
    ).fetchall()
    meta: dict[int, Record] = {}
    invoices_by: dict[int, list[Record]] = {}
    outstanding_by: dict[int, int] = {}
    max_days_by: dict[int, int] = {}
    for row in rows:
        customer_id = int(row["customer_id"])
        if customer_id not in meta:
            meta[customer_id] = {
                "customer_id": customer_id,
                "customer_name": row["customer_name"],
                "customer_email": row["customer_email"],
                "oldest_due_on": row["due_on"],
            }
            invoices_by[customer_id] = []
            outstanding_by[customer_id] = 0
            max_days_by[customer_id] = 0
        days = int(row["days_overdue"])
        invoices_by[customer_id].append(
            {
                "invoice_id": int(row["invoice_id"]),
                "due_on": row["due_on"],
                "days_overdue": days,
                "stage": _dunning_stage(days),
                "outstanding_cents": int(row["outstanding_cents"]),
            }
        )
        outstanding_by[customer_id] += int(row["outstanding_cents"])
        max_days_by[customer_id] = max(max_days_by[customer_id], days)
    customers = []
    for customer_id in sorted(meta, key=lambda cid: (-max_days_by[cid], cid)):
        entry = dict(meta[customer_id])
        entry["invoices"] = invoices_by[customer_id]
        entry["invoice_count"] = len(invoices_by[customer_id])
        entry["outstanding_cents"] = outstanding_by[customer_id]
        entry["max_days_overdue"] = max_days_by[customer_id]
        entry["stage"] = _dunning_stage(max_days_by[customer_id])
        customers.append(entry)
    return {
        "as_of": today.isoformat(),
        "grace_days": grace_days,
        "customers": customers,
        "customer_count": len(customers),
        "invoice_count": len(rows),
        "outstanding_cents": sum(as_int(entry, "outstanding_cents") for entry in customers),
    }
