"""Adjustments: credit notes, refunds and dunning cases.

Each adjustment moves money or chases it through its own lifecycle
and updates the invoice, payment and customer balance it touches in
the same transaction, so the ledger never shows half an adjustment.
Amounts are integer cents throughout; an adjustment that would
over-credit, over-refund or chase a settled invoice refuses loudly.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_int,
    insert,
    load,
    require_positive_cents,
    require_status,
    transition,
)
from voltline.errors import ConflictError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, now_utc


def draft_credit_note(
    conn: sqlite3.Connection,
    *,
    actor: str,
    invoice_id: int,
    amount_cents: int,
    reason: str,
    reference: str | None = None,
    notes: str | None = None,
) -> Record:
    """Draft a credit against an issued or overdue invoice.

    The customer is taken from the invoice, never from the caller, so
    a credit cannot be pointed at one customer's invoice and another
    customer's balance.
    """
    require_positive_cents(amount_cents, "credit amount")
    with transaction(conn):
        credited_invoice = load(conn, "invoice", invoice_id)
        require_status(credited_invoice, "invoice", ("issued", "overdue"), "credit")
        outstanding = as_int(credited_invoice, "total_cents") - as_int(
            credited_invoice, "paid_cents"
        )
        if amount_cents > outstanding:
            raise ConflictError(
                f"credit {amount_cents} exceeds outstanding {outstanding} on invoice {invoice_id}",
                code="credit_exceeds_invoice",
            )
        return insert(
            conn,
            "credit_note",
            actor,
            invoice_id=invoice_id,
            customer_id=as_int(credited_invoice, "customer_id"),
            amount_cents=amount_cents,
            reason=reason,
            status="draft",
            reference=reference,
            notes=notes,
        )


def issue_credit_note(
    conn: sqlite3.Connection, credit_note_id: int, *, actor: str, issued_on: date
) -> Record:
    return transition(
        conn,
        "credit_note",
        credit_note_id,
        target="issued",
        actor=actor,
        allowed=("draft",),
        verb="issue credit",
        issued_on=issued_on.isoformat(),
    )


def apply_credit_note(
    conn: sqlite3.Connection, credit_note_id: int, *, actor: str, applied_on: date
) -> Record:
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
        require_status(invoice, "invoice", ("issued", "overdue"), "apply credit to")
        credit_amount = as_int(note, "amount_cents")
        still_outstanding = as_int(invoice, "total_cents") - as_int(invoice, "paid_cents")
        if credit_amount > still_outstanding:
            raise ConflictError(
                f"credit {credit_note_id} of {credit_amount} exceeds the"
                f" {still_outstanding} still outstanding on invoice"
                f" {invoice_id}",
                code="credit_exceeds_invoice",
            )
        credited_customer_id = as_int(note, "customer_id")
        credited_customer = load(conn, "customer", credited_customer_id)
        apply(
            conn,
            "customer",
            credited_customer_id,
            actor,
            balance_cents=as_int(credited_customer, "balance_cents") - credit_amount,
        )
        new_paid = as_int(invoice, "paid_cents") + credit_amount
        invoice_status = "paid" if new_paid >= as_int(invoice, "total_cents") else invoice["status"]
        apply(conn, "invoice", invoice_id, actor, paid_cents=new_paid, status=invoice_status)
        return apply(
            conn,
            "credit_note",
            credit_note_id,
            actor,
            status="applied",
            applied_on=applied_on.isoformat(),
        )


def void_credit_note(conn: sqlite3.Connection, credit_note_id: int, *, actor: str) -> Record:
    """Void a credit that was never applied; applied credits are history."""
    return transition(
        conn,
        "credit_note",
        credit_note_id,
        target="void",
        actor=actor,
        allowed=("draft", "issued"),
        verb="void credit",
    )


def _processed_refund_total(conn: sqlite3.Connection, payment_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM refunds"
        " WHERE payment_id = ? AND status = 'processed'",
        (payment_id,),
    ).fetchone()
    return int(row["total"])


def request_refund(
    conn: sqlite3.Connection,
    *,
    actor: str,
    payment_id: int,
    amount_cents: int,
    method: str = "original",
    reference: str | None = None,
    reason: str | None = None,
    requested_at: datetime | None = None,
) -> Record:
    """Request a full or partial refund against a completed payment.

    The ceiling is what remains of the payment after refunds already
    processed, so two partial refunds cannot together return more
    than the customer paid. The customer is taken from the payment.
    """
    require_positive_cents(amount_cents, "refund amount")
    with transaction(conn):
        refunded_payment = load(conn, "payment", payment_id)
        require_status(refunded_payment, "payment", ("completed",), "refund")
        remaining = as_int(refunded_payment, "amount_cents") - _processed_refund_total(
            conn, payment_id
        )
        if amount_cents > remaining:
            raise ConflictError(
                f"refund {amount_cents} exceeds the {remaining} left of payment {payment_id}",
                code="refund_exceeds_payment",
            )
        return insert(
            conn,
            "refund",
            actor,
            payment_id=payment_id,
            customer_id=as_int(refunded_payment, "customer_id"),
            amount_cents=amount_cents,
            method=method,
            status="requested",
            requested_at=format_ts(requested_at or now_utc()),
            reference=reference,
            reason=reason,
        )


def approve_refund(conn: sqlite3.Connection, refund_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "refund",
        refund_id,
        target="approved",
        actor=actor,
        allowed=("requested",),
        verb="approve refund",
    )


def reject_refund(conn: sqlite3.Connection, refund_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "refund",
        refund_id,
        target="rejected",
        actor=actor,
        allowed=("requested", "approved"),
        verb="reject refund",
    )


def process_refund(
    conn: sqlite3.Connection, refund_id: int, *, actor: str, processed_at: datetime | None = None
) -> Record:
    """Process an approved refund: balance back up, invoice paid down.

    The payment itself only becomes ``refunded`` once processed
    refunds return its full amount; a partial refund leaves it
    ``completed`` with the remainder still the customer's money paid.
    """
    with transaction(conn):
        refund = load(conn, "refund", refund_id)
        require_status(refund, "refund", ("approved",), "process refund")
        payment_id = as_int(refund, "payment_id")
        payment = load(conn, "payment", payment_id)
        require_status(payment, "payment", ("completed",), "process refund")
        refund_amount = as_int(refund, "amount_cents")
        already = _processed_refund_total(conn, payment_id)
        if already + refund_amount > as_int(payment, "amount_cents"):
            raise ConflictError(
                f"refunds on payment {payment_id} would total"
                f" {already + refund_amount} over its"
                f" {payment['amount_cents']}",
                code="refund_exceeds_payment",
            )
        refund_customer_id = as_int(refund, "customer_id")
        refund_customer = load(conn, "customer", refund_customer_id)
        apply(
            conn,
            "customer",
            refund_customer_id,
            actor,
            balance_cents=as_int(refund_customer, "balance_cents") + refund_amount,
        )
        linked_invoice_id = as_opt_int(payment, "invoice_id")
        if linked_invoice_id is not None:
            linked_invoice = load(conn, "invoice", linked_invoice_id)
            reduced_paid = as_int(linked_invoice, "paid_cents") - refund_amount
            if reduced_paid < 0:
                raise ConflictError(
                    f"refund {refund_id} exceeds what invoice {linked_invoice_id} recorded as paid",
                    code="refund_exceeds_invoice_paid",
                )
            reopened = "issued" if linked_invoice["status"] == "paid" else linked_invoice["status"]
            apply(
                conn, "invoice", linked_invoice_id, actor, paid_cents=reduced_paid, status=reopened
            )
        if already + refund_amount == as_int(payment, "amount_cents"):
            apply(conn, "payment", payment_id, actor, status="refunded")
        return apply(
            conn,
            "refund",
            refund_id,
            actor,
            status="processed",
            processed_at=format_ts(processed_at or now_utc()),
        )


def fail_refund(conn: sqlite3.Connection, refund_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "refund",
        refund_id,
        target="failed",
        actor=actor,
        allowed=("approved",),
        verb="fail refund",
    )


DUNNING_STAGE_ORDER = ("reminder", "first_notice", "final_notice", "collections", "legal")


def open_dunning_case(
    conn: sqlite3.Connection,
    *,
    actor: str,
    invoice_id: int,
    opened_on: date,
    notes: str | None = None,
) -> Record:
    """Open a collection case for an issued or overdue invoice.

    The amount chased is the outstanding balance at opening, taken
    from the invoice; one live case per invoice, so the chase has a
    single owner and stage instead of parallel letters.
    """
    with transaction(conn):
        chased_invoice = load(conn, "invoice", invoice_id)
        require_status(chased_invoice, "invoice", ("issued", "overdue"), "dun")
        outstanding = as_int(chased_invoice, "total_cents") - as_int(chased_invoice, "paid_cents")
        if outstanding <= 0:
            raise ConflictError(
                f"invoice {invoice_id} has nothing outstanding to chase", code="nothing_to_dun"
            )
        live_case = conn.execute(
            "SELECT id FROM dunning_cases WHERE invoice_id = ?"
            " AND status IN ('open', 'promised', 'escalated')",
            (invoice_id,),
        ).fetchone()
        if live_case is not None:
            raise ConflictError(
                f"invoice {invoice_id} already has live dunning case {int(live_case['id'])}",
                code="dunning_case_open",
            )
        return insert(
            conn,
            "dunning_case",
            actor,
            invoice_id=invoice_id,
            customer_id=as_int(chased_invoice, "customer_id"),
            stage="reminder",
            status="open",
            opened_on=opened_on.isoformat(),
            amount_cents=outstanding,
            notes=notes,
        )


def escalate_dunning_case(conn: sqlite3.Connection, case_id: int, *, actor: str) -> Record:
    """Move a case one stage up; legal is the last stage, not a loop."""
    with transaction(conn):
        case = load(conn, "dunning_case", case_id)
        require_status(case, "dunning_case", ("open", "promised", "escalated"), "escalate dunning")
        stage = str(case["stage"])
        stage_index = DUNNING_STAGE_ORDER.index(stage)
        if stage_index == len(DUNNING_STAGE_ORDER) - 1:
            raise ConflictError(
                f"dunning case {case_id} is already at legal stage", code="dunning_at_legal"
            )
        return apply(
            conn,
            "dunning_case",
            case_id,
            actor,
            stage=DUNNING_STAGE_ORDER[stage_index + 1],
            status="escalated",
        )


def promise_dunning_payment(
    conn: sqlite3.Connection, case_id: int, *, actor: str, promised_on: date
) -> Record:
    """Record a customer's promise to pay by a date; stage is kept."""
    with transaction(conn):
        case = load(conn, "dunning_case", case_id)
        require_status(case, "dunning_case", ("open", "escalated"), "record a payment promise on")
        if promised_on.isoformat() < str(case["opened_on"]):
            raise ConflictError(
                f"promise {promised_on} predates case opening {case['opened_on']}",
                code="promise_before_opening",
            )
        return apply(
            conn,
            "dunning_case",
            case_id,
            actor,
            status="promised",
            promised_on=promised_on.isoformat(),
        )


def close_dunning_case(
    conn: sqlite3.Connection, case_id: int, *, actor: str, closed_on: date
) -> Record:
    """Close a case once its invoice is settled, or write it off closed.

    Paid is derived from the invoice, not asserted by the caller: if
    the invoice is paid the case closes as paid, otherwise the
    operator is explicitly closing an unpaid chase and it records
    as closed, so write-offs stay distinguishable from recoveries.
    """
    with transaction(conn):
        case = load(conn, "dunning_case", case_id)
        require_status(case, "dunning_case", ("open", "promised", "escalated"), "close dunning")
        chased = load(conn, "invoice", as_int(case, "invoice_id"))
        outcome = "paid" if chased["status"] == "paid" else "closed"
        return apply(
            conn, "dunning_case", case_id, actor, status=outcome, closed_on=closed_on.isoformat()
        )


def broken_promises(conn: sqlite3.Connection, today: date) -> Record:
    """Promised cases whose promise date passed with money still owed."""
    rows = conn.execute(
        "SELECT dc.id AS case_id, dc.invoice_id, dc.customer_id, dc.stage,"
        " dc.promised_on, dc.amount_cents,"
        " CAST(julianday(?) - julianday(dc.promised_on) AS INTEGER)"
        " AS days_late FROM dunning_cases dc"
        " JOIN invoices inv ON inv.id = dc.invoice_id"
        " WHERE dc.status = 'promised' AND dc.promised_on < ?"
        " AND inv.status IN ('issued', 'overdue')"
        " ORDER BY dc.promised_on, dc.id",
        (today.isoformat(), today.isoformat()),
    ).fetchall()
    broken = [dict(row) for row in rows]
    return {
        "today": today.isoformat(),
        "broken_promises": broken,
        "total": len(broken),
        "amount_cents": sum(int(row["amount_cents"]) for row in broken),
    }
