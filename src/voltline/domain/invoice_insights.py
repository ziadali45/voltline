"""Invoice read models: aging, allocation, credit and dunning.

Money stays integer cents and every preview is read-only: allocation
and credit-note calculations show exactly what a later write would do
without moving a balance, so operators can quote figures safely.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, load, require_positive_cents, validate_limit
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record

_AGING_ORDER = ("current", "1_30", "31_60", "61_90", "over_90", "no_due_date")


def invoice_aging(conn: sqlite3.Connection, today: date) -> Record:
    """Open invoices bucketed by days past due, aggregated in SQL.

    Draft invoices are not yet owed and paid/void rows are history.
    Outstanding is total minus paid, so a part-paid invoice ages only
    on the money still missing.
    """
    stamp = today.isoformat()
    rows = conn.execute(
        "SELECT CASE WHEN due_on IS NULL THEN 'no_due_date'"
        " WHEN julianday(?) - julianday(due_on) <= 0 THEN 'current'"
        " WHEN julianday(?) - julianday(due_on) <= 30 THEN '1_30'"
        " WHEN julianday(?) - julianday(due_on) <= 60 THEN '31_60'"
        " WHEN julianday(?) - julianday(due_on) <= 90 THEN '61_90'"
        " ELSE 'over_90' END AS bucket, COUNT(*) AS invoices,"
        " COALESCE(SUM(total_cents - paid_cents), 0) AS outstanding_cents,"
        " COALESCE(SUM(total_cents), 0) AS total_cents,"
        " COALESCE(SUM(paid_cents), 0) AS paid_cents, MIN(due_on) AS oldest_due_on"
        " FROM invoices WHERE status IN ('issued', 'overdue')"
        " GROUP BY bucket",
        (stamp, stamp, stamp, stamp)).fetchall()
    found = {str(row["bucket"]): dict(row) for row in rows}
    buckets = [found.get(label, {"bucket": label, "invoices": 0,
                                  "outstanding_cents": 0, "total_cents": 0,
                                  "paid_cents": 0, "oldest_due_on": None})
               for label in _AGING_ORDER]
    overdue = [row for row in buckets
               if row["bucket"] not in ("current", "no_due_date")]
    return {
        "as_of": stamp,
        "open_invoices": sum(as_int(row, "invoices") for row in buckets),
        "outstanding_cents": sum(as_int(row, "outstanding_cents") for row in buckets),
        "overdue_invoices": sum(as_int(row, "invoices") for row in overdue),
        "overdue_cents": sum(as_int(row, "outstanding_cents") for row in overdue),
        "buckets": buckets,
    }


def payment_allocation_preview(conn: sqlite3.Connection, customer_id: int,
                               amount_cents: int) -> Record:
    """How a payment would spread over open invoices, oldest due first.

    Read-only: balances and paid amounts do not move. Any amount left
    after every open invoice is covered is reported as unallocated
    rather than silently absorbed.
    """
    require_positive_cents(amount_cents)
    payer = load(conn, "customer", customer_id)
    rows = conn.execute(
        "SELECT id, due_on, total_cents, paid_cents,"
        " total_cents - paid_cents AS outstanding_cents FROM invoices"
        " WHERE customer_id = ? AND status IN ('issued', 'overdue')"
        " AND paid_cents < total_cents"
        " ORDER BY due_on IS NULL, due_on, id", (customer_id,)).fetchall()
    remaining = amount_cents
    allocations = []
    for row in rows:
        owed = int(row["outstanding_cents"])
        allocated = min(owed, remaining)
        remaining -= allocated
        allocations.append({
            "invoice_id": int(row["id"]), "due_on": row["due_on"],
            "outstanding_cents": owed, "allocated_cents": allocated,
            "remaining_cents": owed - allocated,
            "would_close": allocated == owed})
    return {
        "customer_id": customer_id, "customer_name": payer["name"],
        "amount_cents": amount_cents, "allocations": allocations,
        "allocated_cents": amount_cents - remaining,
        "unallocated_cents": remaining,
        "invoices_closed": sum(1 for row in allocations if row["would_close"]),
        "outstanding_after_cents": sum(
            row["remaining_cents"] for row in allocations),
    }


def credit_note_preview(conn: sqlite3.Connection, invoice_id: int,
                        credit_cents: int) -> Record:
    """What a credit note against an invoice would do, exactly.

    The tax share of the credit is proportional to the invoice tax
    over its total, rounded half-up on the exact ratio. Credit above
    the outstanding amount is refused, never clamped to it.
    """
    require_positive_cents(credit_cents, "credit")
    credited = load(conn, "invoice", invoice_id)
    total = as_int(credited, "total_cents")
    paid = as_int(credited, "paid_cents")
    outstanding = total - paid
    if credit_cents > outstanding:
        raise ValidationError(
            f"credit {credit_cents} exceeds outstanding {outstanding}"
            f" on invoice {invoice_id}", code="credit_above_outstanding")
    tax = as_int(credited, "tax_cents")
    tax_share = round_ratio(credit_cents * tax, total) if total else 0
    return {
        "invoice_id": invoice_id, "status": credited["status"],
        "customer_id": as_int(credited, "customer_id"),
        "total_cents": total, "paid_cents": paid, "credit_cents": credit_cents,
        "outstanding_cents": outstanding,
        "tax_credit_cents": tax_share,
        "net_credit_cents": credit_cents - tax_share,
        "new_total_cents": total - credit_cents,
        "new_outstanding_cents": outstanding - credit_cents,
        "would_close": credit_cents == outstanding,
    }


def customer_balance_audit(conn: sqlite3.Connection, customer_id: int) -> Record:
    """Recompute a balance from completed sessions minus payments.

    Refunded payments net to zero and are reported separately, so the
    expected balance is session amounts less completed payments. Any
    drift from the stored balance is the headline figure.
    """
    account = load(conn, "customer", customer_id)
    session_row = conn.execute(
        "SELECT COUNT(*) AS sessions, COALESCE(SUM(amount_cents), 0) AS charged"
        " FROM sessions WHERE customer_id = ? AND status = 'completed'",
        (customer_id,)).fetchone()
    payment_row = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN status = 'completed'"
        " THEN amount_cents ELSE 0 END), 0) AS paid,"
        " COALESCE(SUM(status = 'completed'), 0) AS payments,"
        " COALESCE(SUM(CASE WHEN status = 'refunded'"
        " THEN amount_cents ELSE 0 END), 0) AS refunded FROM payments"
        " WHERE customer_id = ?", (customer_id,)).fetchone()
    invoice_row = conn.execute(
        "SELECT COALESCE(SUM(total_cents - paid_cents), 0) AS outstanding"
        " FROM invoices WHERE customer_id = ?"
        " AND status IN ('issued', 'overdue')", (customer_id,)).fetchone()
    charged = int(session_row["charged"])
    paid = int(payment_row["paid"])
    expected = charged - paid
    stored = as_int(account, "balance_cents")
    limit = as_int(account, "credit_limit_cents")
    return {
        "customer_id": customer_id, "status": account["status"],
        "stored_balance_cents": stored, "expected_balance_cents": expected,
        "difference_cents": stored - expected, "matches": stored == expected,
        "completed_sessions": int(session_row["sessions"]), "charged_cents": charged,
        "completed_payments": int(payment_row["payments"]), "paid_cents": paid,
        "refunded_cents": int(payment_row["refunded"]),
        "invoice_outstanding_cents": int(invoice_row["outstanding"]),
        "credit_limit_cents": limit, "credit_headroom_cents": limit - stored,
        "credit_used_permille": round_ratio(stored * 1000, limit) if limit else 0,
        "over_credit_limit": stored > limit,
    }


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
        " WHERE invoice_id = ?", (invoice_id,)).fetchone()
    claimed = [dict(row) for row in conn.execute(
        "SELECT id, connector_id, tariff_id, started_at, ended_at, energy_mwh,"
        " amount_cents, tax_cents, idle_minutes FROM sessions"
        " WHERE invoice_id = ? ORDER BY ended_at, id LIMIT ?",
        (invoice_id, limit)).fetchall()]
    payments = [dict(row) for row in conn.execute(
        "SELECT id, amount_cents, method, status, reference, received_at"
        " FROM payments WHERE invoice_id = ? ORDER BY received_at, id",
        (invoice_id,)).fetchall()]
    total, paid = as_int(detailed, "total_cents"), as_int(detailed, "paid_cents")
    claimed_total = int(totals["claimed"])
    return {
        "invoice": {
            "id": invoice_id, "status": detailed["status"],
            "period": [detailed["period_start"], detailed["period_end"]],
            "due_on": detailed["due_on"],
            "subtotal_cents": as_int(detailed, "subtotal_cents"),
            "tax_bps": as_int(detailed, "tax_bps"),
            "tax_cents": as_int(detailed, "tax_cents"),
            "total_cents": total, "paid_cents": paid,
            "outstanding_cents": total - paid,
            "paid_permille": round_ratio(paid * 1000, total) if total else 0,
        },
        "customer": {"id": as_int(customer, "id"), "name": customer["name"],
                     "email": customer["email"], "status": customer["status"]},
        "claimed_totals": {
            "sessions": claimed_total, "energy_mwh": int(totals["energy_mwh"]),
            "amount_cents": int(totals["amount_cents"]),
            "tax_cents": int(totals["claimed_tax"])},
        "sessions": claimed, "sessions_returned": len(claimed),
        "sessions_total": claimed_total, "limit": limit,
        "truncated": claimed_total > len(claimed),
        "payments": payments,
        "payments_completed_cents": sum(
            int(row["amount_cents"]) for row in payments
            if row["status"] == "completed"),
    }


_DUNNING_STAGES = ((7, "reminder_1"), (30, "reminder_2"),
                   (60, "escalation"), (None, "collections"))


def _dunning_stage(days_overdue: int) -> str:
    for ceiling, stage in _DUNNING_STAGES:
        if ceiling is None or days_overdue <= ceiling:
            return stage
    raise AssertionError("unreachable: final stage has no ceiling")


def dunning_plan(conn: sqlite3.Connection, today: date,
                 grace_days: int = 3) -> Record:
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
        (today.isoformat(), cutoff)).fetchall()
    meta: dict[int, Record] = {}
    invoices_by: dict[int, list[Record]] = {}
    outstanding_by: dict[int, int] = {}
    max_days_by: dict[int, int] = {}
    for row in rows:
        customer_id = int(row["customer_id"])
        if customer_id not in meta:
            meta[customer_id] = {
                "customer_id": customer_id, "customer_name": row["customer_name"],
                "customer_email": row["customer_email"],
                "oldest_due_on": row["due_on"]}
            invoices_by[customer_id] = []
            outstanding_by[customer_id] = 0
            max_days_by[customer_id] = 0
        days = int(row["days_overdue"])
        invoices_by[customer_id].append({
            "invoice_id": int(row["invoice_id"]), "due_on": row["due_on"],
            "days_overdue": days, "stage": _dunning_stage(days),
            "outstanding_cents": int(row["outstanding_cents"])})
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
        "as_of": today.isoformat(), "grace_days": grace_days,
        "customers": customers, "customer_count": len(customers),
        "invoice_count": len(rows),
        "outstanding_cents": sum(as_int(entry, "outstanding_cents")
                                 for entry in customers),
    }
