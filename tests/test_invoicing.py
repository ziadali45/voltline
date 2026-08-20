"""Invoicing, payments, refunds, overdue sweep and statements."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, completed_session, generated_invoice, make
from voltline.domain import invoicing
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid


def test_invoice_claims_sessions_once(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=9)
    completed_session(conn, network, end_meter=11_000_000)
    claimed_invoice = generated_invoice(conn, network)
    assert claimed_invoice["session_count"] == 2
    assert claimed_invoice["subtotal_cents"] == 950 + 500
    assert claimed_invoice["total_cents"] == 1450
    assert claimed_invoice["status"] == "draft"
    empty_invoice = generated_invoice(conn, network)
    assert empty_invoice["session_count"] == 0
    assert empty_invoice["total_cents"] == 0


def test_invoice_tax_at_invoice_level(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    taxed_invoice = generated_invoice(conn, network, tax_bps=2000)
    assert taxed_invoice["subtotal_cents"] == 950
    assert taxed_invoice["tax_cents"] == 190
    assert taxed_invoice["total_cents"] == 1140


def test_issue_pay_and_balance(
    conn: sqlite3.Connection, network: dict[str, Record], dec12_session: Record, customer_id: int
) -> None:
    issued_invoice = generated_invoice(conn, network)
    issued_invoice_id = rid(issued_invoice)
    with pytest.raises(StateError):
        invoicing.record_payment(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            amount_cents=950,
            method="card",
            invoice_id=issued_invoice_id,
        )
    invoicing.issue_invoice(conn, issued_invoice_id, actor=ACTOR)
    with pytest.raises(ConflictError) as excinfo:
        invoicing.record_payment(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            amount_cents=951,
            method="card",
            invoice_id=issued_invoice_id,
        )
    assert excinfo.value.code == "overpayment"
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        amount_cents=400,
        method="card",
        invoice_id=issued_invoice_id,
        reference="PAY-1",
    )
    partial = get_record(conn, get_entity("invoice"), issued_invoice_id)
    assert partial["status"] == "issued"
    assert partial["paid_cents"] == 400
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        amount_cents=550,
        method="bank_transfer",
        invoice_id=issued_invoice_id,
        reference="PAY-2",
    )
    paid = get_record(conn, get_entity("invoice"), issued_invoice_id)
    assert paid["status"] == "paid"
    customer = get_record(conn, get_entity("customer"), customer_id)
    assert customer["balance_cents"] == 0


def test_refund_reverses_exactly(
    conn: sqlite3.Connection, network: dict[str, Record], dec13_session: Record, customer_id: int
) -> None:
    wallet_invoice = generated_invoice(conn, network)
    wallet_invoice_id = rid(wallet_invoice)
    invoicing.issue_invoice(conn, wallet_invoice_id, actor=ACTOR)
    payment = invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        amount_cents=950,
        method="wallet",
        invoice_id=wallet_invoice_id,
    )
    refunded = invoicing.refund_payment(conn, rid(payment), actor=ACTOR)
    assert refunded["status"] == "refunded"
    wallet_invoice_after = get_record(conn, get_entity("invoice"), wallet_invoice_id)
    assert wallet_invoice_after["status"] == "issued"
    assert wallet_invoice_after["paid_cents"] == 0
    customer = get_record(conn, get_entity("customer"), customer_id)
    assert customer["balance_cents"] == 950
    with pytest.raises(StateError):
        invoicing.refund_payment(conn, rid(payment), actor=ACTOR)


def test_void_releases_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec14_session: Record,
) -> None:
    voided_invoice = generated_invoice(conn, network)
    invoicing.void_invoice(conn, rid(voided_invoice), actor=ACTOR)
    rebilled = generated_invoice(conn, network)
    assert rebilled["session_count"] == 1
    assert rebilled["total_cents"] == 950


def test_void_refused_after_payment(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=15)
    part_paid_invoice = generated_invoice(conn, network)
    part_paid_invoice_id = rid(part_paid_invoice)
    invoicing.issue_invoice(conn, part_paid_invoice_id, actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        amount_cents=100,
        method="cash",
        invoice_id=part_paid_invoice_id,
    )
    with pytest.raises(ConflictError):
        invoicing.void_invoice(conn, part_paid_invoice_id, actor=ACTOR)


def test_overdue_sweep_and_statement(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=16)
    overdue_invoice = generated_invoice(conn, network, due_days=5)
    invoicing.issue_invoice(conn, rid(overdue_invoice), actor=ACTOR)
    result = invoicing.sweep_overdue_invoices(conn, actor=ACTOR, today=date(2027, 1, 10))
    assert result["overdue"] == 1
    statement = invoicing.customer_statement(conn, rid(network["customer"]))
    assert statement["completed_sessions"] == 1
    assert statement["energy_mwh"] == 20_000_000
    assert statement["outstanding_cents"] == 950
    assert statement["overdue_invoices"] == 1
    assert statement["balance_cents"] == 950


def test_payment_validation(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    with pytest.raises(ValidationError):
        invoicing.record_payment(
            conn, actor=ACTOR, customer_id=customer_id, amount_cents=0, method="card"
        )
    other_payer = make(conn, "customer")
    completed_session(conn, network, day=17)
    guarded_invoice = generated_invoice(conn, network)
    invoicing.issue_invoice(conn, rid(guarded_invoice), actor=ACTOR)
    with pytest.raises(ConflictError):
        invoicing.record_payment(
            conn,
            actor=ACTOR,
            customer_id=rid(other_payer),
            amount_cents=10,
            method="card",
            invoice_id=rid(guarded_invoice),
        )
