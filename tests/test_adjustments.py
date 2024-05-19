"""Credit notes, refunds and dunning cases over seeded invoices."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, expect, field_of, issued_invoice, status_of
from voltline.domain import adjustments, invoicing
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid


def test_credit_note_apply(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice = issued_invoice(conn, network)  # 950 cents, balance 950
    note = adjustments.draft_credit_note(
        conn, actor=ACTOR, invoice_id=rid(invoice), amount_cents=350,
        reason="outage", reference="CN-1", notes="site offline 2h")
    expect(note, status="draft", amount_cents=350, reason="outage",
           customer_id=rid(network["customer"]), invoice_id=rid(invoice),
           issued_on=None, applied_on=None)
    issued = adjustments.issue_credit_note(
        conn, rid(note), actor=ACTOR, issued_on=date(2026, 12, 20))
    expect(issued, status="issued", issued_on="2026-12-20", reference="CN-1")
    applied = adjustments.apply_credit_note(
        conn, rid(note), actor=ACTOR, applied_on=date(2026, 12, 21))
    expect(applied, status="applied", applied_on="2026-12-21", amount_cents=350)
    assert field_of(conn, "invoice", rid(invoice), "paid_cents") == 350
    assert status_of(conn, "invoice", rid(invoice)) == "issued"
    assert field_of(conn, "customer", rid(network["customer"]),
                    "balance_cents") == 600
    settling = adjustments.draft_credit_note(
        conn, actor=ACTOR, invoice_id=rid(invoice), amount_cents=600,
        reason="goodwill")
    adjustments.issue_credit_note(conn, rid(settling), actor=ACTOR,
                                  issued_on=date(2026, 12, 22))
    adjustments.apply_credit_note(conn, rid(settling), actor=ACTOR,
                                  applied_on=date(2026, 12, 22))
    assert status_of(conn, "invoice", rid(invoice)) == "paid"
    assert field_of(conn, "customer", rid(network["customer"]),
                    "balance_cents") == 0


def test_credit_note_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice = issued_invoice(conn, network)
    with pytest.raises(ConflictError) as exceeds:
        adjustments.draft_credit_note(
            conn, actor=ACTOR, invoice_id=rid(invoice), amount_cents=951,
            reason="billing_error")
    assert exceeds.value.code == "credit_exceeds_invoice"
    with pytest.raises(ValidationError) as amount:
        adjustments.draft_credit_note(
            conn, actor=ACTOR, invoice_id=rid(invoice), amount_cents=0,
            reason="goodwill")
    assert amount.value.code == "bad_amount"
    note = adjustments.draft_credit_note(
        conn, actor=ACTOR, invoice_id=rid(invoice), amount_cents=950,
        reason="duplicate_charge")
    adjustments.issue_credit_note(conn, rid(note), actor=ACTOR,
                                  issued_on=date(2026, 12, 20))
    invoicing.record_payment(conn, actor=ACTOR,
                             customer_id=rid(network["customer"]),
                             amount_cents=950, method="card",
                             invoice_id=rid(invoice))
    with pytest.raises(StateError) as stale:
        adjustments.apply_credit_note(conn, rid(note), actor=ACTOR,
                                      applied_on=date(2026, 12, 21))
    assert "paid" in str(stale.value)
    voided = adjustments.void_credit_note(conn, rid(note), actor=ACTOR)
    expect(voided, status="void", reason="duplicate_charge", amount_cents=950)


def _paid_invoice(conn: sqlite3.Connection, network: dict[str, Record]) -> tuple[Record, Record]:
    paid_invoice = issued_invoice(conn, network)
    payment = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        amount_cents=950, method="card", invoice_id=rid(paid_invoice),
        reference="PAY-ADJ-1")
    return paid_invoice, payment


def test_partial_refund_steps(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice, payment = _paid_invoice(conn, network)
    assert status_of(conn, "invoice", rid(invoice)) == "paid"
    first = adjustments.request_refund(
        conn, actor=ACTOR, payment_id=rid(payment), amount_cents=400,
        method="card", reason="charger faulted", reference="RF-1")
    expect(first, status="requested", amount_cents=400, method="card",
           customer_id=rid(network["customer"]), processed_at=None)
    adjustments.approve_refund(conn, rid(first), actor=ACTOR)
    processed = adjustments.process_refund(conn, rid(first), actor=ACTOR)
    expect(processed, status="processed", reason="charger faulted",
           reference="RF-1")
    assert processed["processed_at"] is not None
    assert status_of(conn, "payment", rid(payment)) == "completed"
    assert status_of(conn, "invoice", rid(invoice)) == "issued"
    assert field_of(conn, "invoice", rid(invoice), "paid_cents") == 550
    assert field_of(conn, "customer", rid(network["customer"]),
                    "balance_cents") == 400
    second = adjustments.request_refund(
        conn, actor=ACTOR, payment_id=rid(payment), amount_cents=550,
        reference="RF-2")
    adjustments.approve_refund(conn, rid(second), actor=ACTOR)
    adjustments.process_refund(conn, rid(second), actor=ACTOR)
    assert status_of(conn, "payment", rid(payment)) == "refunded"
    assert field_of(conn, "invoice", rid(invoice), "paid_cents") == 0
    assert field_of(conn, "customer", rid(network["customer"]),
                    "balance_cents") == 950


def test_refund_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invoice, payment = _paid_invoice(conn, network)
    with pytest.raises(ConflictError) as exceeds:
        adjustments.request_refund(conn, actor=ACTOR,
                                   payment_id=rid(payment), amount_cents=951)
    assert exceeds.value.code == "refund_exceeds_payment"
    partial = adjustments.request_refund(
        conn, actor=ACTOR, payment_id=rid(payment), amount_cents=300,
        reference="RF-PART")
    adjustments.approve_refund(conn, rid(partial), actor=ACTOR)
    adjustments.process_refund(conn, rid(partial), actor=ACTOR)
    with pytest.raises(ConflictError) as legacy:
        invoicing.refund_payment(conn, rid(payment), actor=ACTOR)
    assert legacy.value.code == "payment_partly_refunded"
    rejected = adjustments.request_refund(
        conn, actor=ACTOR, payment_id=rid(payment), amount_cents=100,
        reference="RF-NO")
    outcome = adjustments.reject_refund(conn, rid(rejected), actor=ACTOR)
    expect(outcome, status="rejected", amount_cents=100, reference="RF-NO")
    failing = adjustments.request_refund(
        conn, actor=ACTOR, payment_id=rid(payment), amount_cents=100,
        reference="RF-FAIL")
    adjustments.approve_refund(conn, rid(failing), actor=ACTOR)
    failed = adjustments.fail_refund(conn, rid(failing), actor=ACTOR)
    expect(failed, status="failed", reference="RF-FAIL")
    assert field_of(conn, "invoice", rid(invoice), "paid_cents") == 650
