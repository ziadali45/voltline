"""Customer invoicing and payments.

An invoice claims a customer's completed, not-yet-invoiced sessions in
a period: the sessions are stamped with the invoice id in the same
transaction, so a session can never be billed twice. Payments allocate
against an invoice and reduce the customer balance; overpayment is
refused rather than clamped, and refunds reverse a payment exactly.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, as_opt_int, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.money import bps_of
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import format_ts, now_utc, period_bounds


def generate_invoice(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    period_start: date,
    period_end: date,
    tax_bps: int = 0,
    due_days: int = 14,
) -> Record:
    if due_days < 0:
        raise ValidationError("due days must not be negative", code="negative_due")
    first, last = period_bounds(period_start, period_end)
    with transaction(conn):
        load(conn, "customer", customer_id)
        rows = conn.execute(
            "SELECT id, amount_cents, tax_cents FROM sessions"
            " WHERE customer_id = ? AND status = 'completed' AND invoice_id IS NULL"
            " AND ended_at >= ? AND ended_at < ? ORDER BY ended_at, id",
            (customer_id, first, last),
        ).fetchall()
        # Session amounts already include tariff tax; invoice tax applies
        # only when the operator bills tax at invoice level instead.
        gross = sum(int(row["amount_cents"]) for row in rows)
        session_tax = sum(int(row["tax_cents"]) for row in rows)
        subtotal = gross - session_tax
        tax = bps_of(subtotal, tax_bps) if tax_bps else session_tax
        total = subtotal + tax
        invoice = create_record(
            conn,
            get_entity("invoice"),
            {
                "customer_id": customer_id,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "status": "draft",
                "subtotal_cents": subtotal,
                "tax_bps": tax_bps,
                "tax_cents": tax,
                "total_cents": total,
                "paid_cents": 0,
                "due_on": (period_end + timedelta(days=due_days)).isoformat(),
            },
            actor=actor,
            allow_protected=True,
        )
        for row in rows:
            update_record(
                conn, get_entity("session"), int(row["id"]),
                {"invoice_id": invoice["id"]}, actor=actor, allow_protected=True,
            )
    return {**invoice, "session_count": len(rows)}


def issue_invoice(conn: sqlite3.Connection, invoice_id: int, *, actor: str) -> Record:
    with transaction(conn):
        invoice = load(conn, "invoice", invoice_id)
        require_status(invoice, "invoice", ("draft",), "issue")
        return update_record(
            conn, get_entity("invoice"), invoice_id, {"status": "issued"}, actor=actor
        )


def void_invoice(conn: sqlite3.Connection, invoice_id: int, *, actor: str) -> Record:
    """Void an unpaid invoice and release its sessions for re-billing."""
    with transaction(conn):
        invoice = load(conn, "invoice", invoice_id)
        require_status(invoice, "invoice", ("draft", "issued", "overdue"), "void")
        if as_int(invoice, "paid_cents") > 0:
            raise ConflictError(
                f"invoice {invoice_id} has payments and cannot be voided",
                code="invoice_paid_partly",
            )
        rows = conn.execute(
            "SELECT id FROM sessions WHERE invoice_id = ? ORDER BY id", (invoice_id,)
        ).fetchall()
        for row in rows:
            update_record(
                conn, get_entity("session"), int(row["id"]),
                {"invoice_id": None}, actor=actor, allow_protected=True,
            )
        return update_record(
            conn, get_entity("invoice"), invoice_id, {"status": "void"}, actor=actor
        )


def sweep_overdue_invoices(
    conn: sqlite3.Connection, *, actor: str, today: date
) -> Record:
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM invoices WHERE status = 'issued' AND due_on IS NOT NULL"
            " AND due_on < ? ORDER BY id",
            (today.isoformat(),),
        ).fetchall()
        for row in rows:
            update_record(
                conn, get_entity("invoice"), int(row["id"]),
                {"status": "overdue"}, actor=actor,
            )
    return {"overdue": len(rows), "as_of": today.isoformat()}


def record_payment(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    amount_cents: int,
    method: str,
    invoice_id: int | None = None,
    reference: str | None = None,
    received_at: datetime | None = None,
) -> Record:
    """Record money received; allocates to an invoice and cuts the balance."""
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive", code="bad_amount")
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        invoice = None
        if invoice_id is not None:
            invoice = load(conn, "invoice", invoice_id)
            if as_int(invoice, "customer_id") != customer_id:
                raise ConflictError(
                    f"invoice {invoice_id} belongs to another customer",
                    code="invoice_customer",
                )
            require_status(invoice, "invoice", ("issued", "overdue"), "pay")
            outstanding = as_int(invoice, "total_cents") - as_int(invoice, "paid_cents")
            if amount_cents > outstanding:
                raise ConflictError(
                    f"payment {amount_cents} exceeds outstanding {outstanding}"
                    f" on invoice {invoice_id}",
                    code="overpayment",
                )
        payment = create_record(
            conn,
            get_entity("payment"),
            {
                "customer_id": customer_id,
                "invoice_id": invoice_id,
                "amount_cents": amount_cents,
                "method": method,
                "status": "completed",
                "reference": reference,
                "received_at": format_ts(received_at or now_utc()),
            },
            actor=actor,
        )
        update_record(
            conn,
            get_entity("customer"),
            customer_id,
            {"balance_cents": as_int(customer, "balance_cents") - amount_cents},
            actor=actor,
            allow_protected=True,
        )
        if invoice is not None:
            paid = as_int(invoice, "paid_cents") + amount_cents
            status = "paid" if paid >= as_int(invoice, "total_cents") else invoice["status"]
            update_record(
                conn,
                get_entity("invoice"),
                as_int(invoice, "id"),
                {"paid_cents": paid, "status": status},
                actor=actor,
                allow_protected=True,
            )
    return payment


def refund_payment(conn: sqlite3.Connection, payment_id: int, *, actor: str) -> Record:
    """Reverse a completed payment exactly: balance and invoice restored."""
    with transaction(conn):
        payment = load(conn, "payment", payment_id)
        require_status(payment, "payment", ("completed",), "refund")
        amount = as_int(payment, "amount_cents")
        customer_id = as_int(payment, "customer_id")
        customer = load(conn, "customer", customer_id)
        update_record(
            conn,
            get_entity("customer"),
            customer_id,
            {"balance_cents": as_int(customer, "balance_cents") + amount},
            actor=actor,
            allow_protected=True,
        )
        invoice_id = as_opt_int(payment, "invoice_id")
        if invoice_id is not None:
            invoice = load(conn, "invoice", invoice_id)
            paid = as_int(invoice, "paid_cents") - amount
            status = "issued" if invoice["status"] == "paid" else invoice["status"]
            update_record(
                conn,
                get_entity("invoice"),
                invoice_id,
                {"paid_cents": paid, "status": status},
                actor=actor,
                allow_protected=True,
            )
        return update_record(
            conn, get_entity("payment"), payment_id, {"status": "refunded"}, actor=actor
        )


def customer_statement(conn: sqlite3.Connection, customer_id: int) -> Record:
    """Balance, open invoices and recent activity totals for one customer."""
    customer = load(conn, "customer", customer_id)
    row = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM sessions WHERE customer_id = ?"
        "   AND status = 'completed') AS sessions,"
        " (SELECT COALESCE(SUM(energy_mwh), 0) FROM sessions"
        "   WHERE customer_id = ? AND status = 'completed') AS energy,"
        " (SELECT COALESCE(SUM(total_cents - paid_cents), 0) FROM invoices"
        "   WHERE customer_id = ? AND status IN ('issued', 'overdue')) AS outstanding,"
        " (SELECT COUNT(*) FROM invoices WHERE customer_id = ?"
        "   AND status = 'overdue') AS overdue",
        (customer_id, customer_id, customer_id, customer_id),
    ).fetchone()
    return {
        "customer_id": customer_id,
        "name": customer["name"],
        "status": customer["status"],
        "balance_cents": as_int(customer, "balance_cents"),
        "credit_limit_cents": as_int(customer, "credit_limit_cents"),
        "completed_sessions": int(row["sessions"]),
        "energy_mwh": int(row["energy"]),
        "outstanding_cents": int(row["outstanding"]),
        "overdue_invoices": int(row["overdue"]),
    }
