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

from voltline.domain import common
from voltline.domain.common import apply, apply_many, as_int, as_opt_int, insert, load
from voltline.errors import ConflictError, ValidationError
from voltline.money import bps_of
from voltline.store import Record, transaction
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
    with transaction(conn):
        invoiced_customer = load(conn, "customer", customer_id)
        rows = conn.execute(
            "SELECT id, amount_cents, tax_cents FROM sessions"
            " WHERE customer_id = ? AND status = 'completed' AND invoice_id IS NULL"
            " AND ended_at >= ? AND ended_at < ? ORDER BY ended_at, id",
            (as_int(invoiced_customer, "id"), *period_bounds(period_start, period_end)),
        ).fetchall()
        # Session amounts already include tariff tax; invoice tax applies
        # only when the operator bills tax at invoice level instead.
        gross = sum(int(row["amount_cents"]) for row in rows)
        session_tax = sum(int(row["tax_cents"]) for row in rows)
        subtotal = gross - session_tax
        tax = bps_of(subtotal, tax_bps) if tax_bps else session_tax
        total = subtotal + tax
        invoice = insert(
            conn,
            "invoice",
            actor,
            customer_id=customer_id,
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
            status="draft",
            subtotal_cents=subtotal,
            tax_bps=tax_bps,
            tax_cents=tax,
            total_cents=total,
            paid_cents=0,
            due_on=(period_end + timedelta(days=due_days)).isoformat(),
        )
        apply_many(
            conn, "session", [int(row["id"]) for row in rows], actor, invoice_id=invoice["id"]
        )
    return {**invoice, "session_count": len(rows)}


def issue_invoice(conn: sqlite3.Connection, invoice_id: int, *, actor: str) -> Record:
    return common.transition(
        conn, "invoice", invoice_id, actor=actor, allowed=("draft",), target="issued", verb="issue"
    )


def void_invoice(conn: sqlite3.Connection, invoice_id: int, *, actor: str) -> Record:
    """Void an unpaid invoice and release its sessions for re-billing."""
    with transaction(conn):
        invoice = load(conn, "invoice", invoice_id)
        common.require_status(invoice, "invoice", ("draft", "issued", "overdue"), "void")
        if as_int(invoice, "paid_cents") > 0:
            raise ConflictError(
                f"invoice {invoice_id} has payments and cannot be voided",
                code="invoice_paid_partly",
            )
        rows = conn.execute(
            "SELECT id FROM sessions WHERE invoice_id = ? ORDER BY id", (invoice_id,)
        ).fetchall()
        apply_many(conn, "session", [int(row["id"]) for row in rows], actor, invoice_id=None)
        return apply(conn, "invoice", invoice_id, actor, status="void")


def sweep_overdue_invoices(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    ids = common.sweep_due(
        conn,
        "invoice",
        actor=actor,
        date_field="due_on",
        before=today,
        from_statuses=("issued",),
        target="overdue",
    )
    return {"overdue": len(ids), "as_of": today.isoformat()}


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
    common.require_positive_cents(amount_cents, "payment amount")
    with transaction(conn):
        paying_customer = load(conn, "customer", customer_id)
        invoice = None
        if invoice_id is not None:
            invoice = load(conn, "invoice", invoice_id)
            if as_int(invoice, "customer_id") != customer_id:
                raise ConflictError(
                    f"invoice {invoice_id} belongs to another customer",
                    code="invoice_customer",
                )
            common.require_status(invoice, "invoice", ("issued", "overdue"), "pay")
            outstanding = as_int(invoice, "total_cents") - as_int(invoice, "paid_cents")
            if amount_cents > outstanding:
                raise ConflictError(
                    f"payment {amount_cents} exceeds outstanding {outstanding}"
                    f" on invoice {invoice_id}",
                    code="overpayment",
                )
        payment = insert(
            conn,
            "payment",
            actor,
            customer_id=customer_id,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            method=method,
            status="completed",
            reference=reference,
            received_at=format_ts(received_at or now_utc()),
        )
        apply(
            conn,
            "customer",
            customer_id,
            actor,
            balance_cents=as_int(paying_customer, "balance_cents") - amount_cents,
        )
        if invoice is not None:
            paid = as_int(invoice, "paid_cents") + amount_cents
            status = "paid" if paid >= as_int(invoice, "total_cents") else invoice["status"]
            apply(conn, "invoice", as_int(invoice, "id"), actor, paid_cents=paid, status=status)
    return payment


def refund_payment(conn: sqlite3.Connection, payment_id: int, *, actor: str) -> Record:
    """Reverse a completed payment exactly: balance and invoice restored."""
    with transaction(conn):
        payment = load(conn, "payment", payment_id)
        common.require_status(payment, "payment", ("completed",), "refund")
        processed = conn.execute(
            "SELECT COUNT(*) AS n FROM refunds WHERE payment_id = ? AND status = 'processed'",
            (payment_id,),
        ).fetchone()
        if int(processed["n"]):
            raise ConflictError(
                f"payment {payment_id} already has processed refunds;"
                " refund the remainder through a refund record",
                code="payment_partly_refunded",
            )
        amount = as_int(payment, "amount_cents")
        customer_id = as_int(payment, "customer_id")
        refunded_customer = load(conn, "customer", customer_id)
        apply(
            conn,
            "customer",
            customer_id,
            actor,
            balance_cents=as_int(refunded_customer, "balance_cents") + amount,
        )
        invoice_id = as_opt_int(payment, "invoice_id")
        if invoice_id is not None:
            invoice = load(conn, "invoice", invoice_id)
            paid = as_int(invoice, "paid_cents") - amount
            status = "issued" if invoice["status"] == "paid" else invoice["status"]
            apply(conn, "invoice", invoice_id, actor, paid_cents=paid, status=status)
        return apply(conn, "payment", payment_id, actor, status="refunded")


def customer_statement(conn: sqlite3.Connection, customer_id: int) -> Record:
    """Balance, open invoices and recent activity totals for one customer."""
    statement_customer = load(conn, "customer", customer_id)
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
        "name": statement_customer["name"],
        "status": statement_customer["status"],
        "balance_cents": as_int(statement_customer, "balance_cents"),
        "credit_limit_cents": as_int(statement_customer, "credit_limit_cents"),
        "completed_sessions": int(row["sessions"]),
        "energy_mwh": int(row["energy"]),
        "outstanding_cents": int(row["outstanding"]),
        "overdue_invoices": int(row["overdue"]),
    }
