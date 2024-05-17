"""Adjustments: credit notes, refunds and dunning cases.

Each adjustment moves money or chases it through its own lifecycle
and updates the invoice, payment and customer balance it touches in
the same transaction, so the ledger never shows half an adjustment.
Amounts are integer cents throughout; an adjustment that would
over-credit, over-refund or chase a settled invoice refuses loudly.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_positive_cents,
    require_status,
    transition,
)
from voltline.errors import ConflictError
from voltline.store import Record, transaction


def draft_credit_note(conn: sqlite3.Connection, *, actor: str,
                      invoice_id: int, amount_cents: int, reason: str,
                      reference: str | None = None,
                      notes: str | None = None) -> Record:
    """Draft a credit against an issued or overdue invoice.

    The customer is taken from the invoice, never from the caller, so
    a credit cannot be pointed at one customer's invoice and another
    customer's balance.
    """
    require_positive_cents(amount_cents, "credit amount")
    with transaction(conn):
        credited_invoice = load(conn, "invoice", invoice_id)
        require_status(credited_invoice, "invoice", ("issued", "overdue"),
                       "credit")
        outstanding = as_int(credited_invoice, "total_cents") \
            - as_int(credited_invoice, "paid_cents")
        if amount_cents > outstanding:
            raise ConflictError(
                f"credit {amount_cents} exceeds outstanding {outstanding}"
                f" on invoice {invoice_id}", code="credit_exceeds_invoice")
        return insert(conn, "credit_note", actor, invoice_id=invoice_id,
            customer_id=as_int(credited_invoice, "customer_id"),
            amount_cents=amount_cents, reason=reason, status="draft",
            reference=reference, notes=notes)


def issue_credit_note(conn: sqlite3.Connection, credit_note_id: int, *,
                      actor: str, issued_on: date) -> Record:
    return transition(conn, "credit_note", credit_note_id, target="issued",
                      actor=actor, allowed=("draft",), verb="issue credit",
                      issued_on=issued_on.isoformat())


def apply_credit_note(conn: sqlite3.Connection, credit_note_id: int, *,
                      actor: str, applied_on: date) -> Record:
    """Apply an issued credit: invoice paid up, customer balance down.

    Outstanding is re-checked at apply time, because a payment may
    have landed since the credit was drafted; applying beyond what
    is still owed refuses instead of driving the invoice negative.
    """
    with transaction(conn):
        note = load(conn, "credit_note", credit_note_id)
        require_status(note, "credit_note", ("issued",), "apply credit")
        invoice_id = as_int(note, "invoice_id")
        invoice = load(conn, "invoice", invoice_id)
        require_status(invoice, "invoice", ("issued", "overdue"),
                       "apply credit to")
        credit_amount = as_int(note, "amount_cents")
        still_outstanding = as_int(invoice, "total_cents") \
            - as_int(invoice, "paid_cents")
        if credit_amount > still_outstanding:
            raise ConflictError(
                f"credit {credit_note_id} of {credit_amount} exceeds the"
                f" {still_outstanding} still outstanding on invoice"
                f" {invoice_id}", code="credit_exceeds_invoice")
        credited_customer_id = as_int(note, "customer_id")
        credited_customer = load(conn, "customer", credited_customer_id)
        apply(conn, "customer", credited_customer_id, actor,
              balance_cents=as_int(credited_customer, "balance_cents")
              - credit_amount)
        new_paid = as_int(invoice, "paid_cents") + credit_amount
        invoice_status = "paid" if new_paid >= as_int(invoice, "total_cents") \
            else invoice["status"]
        apply(conn, "invoice", invoice_id, actor, paid_cents=new_paid,
              status=invoice_status)
        return apply(conn, "credit_note", credit_note_id, actor,
                     status="applied", applied_on=applied_on.isoformat())


def void_credit_note(conn: sqlite3.Connection, credit_note_id: int, *, actor: str) -> Record:
    """Void a credit that was never applied; applied credits are history."""
    return transition(conn, "credit_note", credit_note_id, target="void",
                      actor=actor, allowed=("draft", "issued"),
                      verb="void credit")
