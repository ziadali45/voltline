"""Invoicing, payments, refunds, overdue sweep and statements."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime

import pytest
from conftest import ACTOR, make

from voltline.domain import charging, invoicing
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)


def _completed(conn: sqlite3.Connection, network: dict[str, Record],
               end_meter: int = 21_000_000) -> Record:
    session = charging.start_session(
        conn, actor=ACTOR, connector_id=int(network["connector"]["id"]),  # type: ignore[arg-type]
        tariff_id=int(network["tariff"]["id"]),  # type: ignore[arg-type]
        customer_id=int(network["customer"]["id"]), start_meter_mwh=1_000_000,  # type: ignore[arg-type]
        started_at=T0,
    )
    return charging.stop_session(
        conn, int(session["id"]), actor=ACTOR, end_meter_mwh=end_meter, ended_at=T1)  # type: ignore[arg-type]


def _invoice(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=int(network["customer"]["id"]),  # type: ignore[arg-type]
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31), **kw,  # type: ignore[arg-type]
    )


def test_invoice_claims_sessions_once(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    _completed(conn, network, end_meter=11_000_000)
    invoice = _invoice(conn, network)
    assert invoice["session_count"] == 2
    assert invoice["subtotal_cents"] == 950 + 500
    assert invoice["total_cents"] == 1450
    assert invoice["status"] == "draft"
    again = _invoice(conn, network)
    assert again["session_count"] == 0
    assert again["total_cents"] == 0


def test_invoice_tax_at_invoice_level(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network, tax_bps=2000)
    assert invoice["subtotal_cents"] == 950
    assert invoice["tax_cents"] == 190
    assert invoice["total_cents"] == 1140


def test_issue_pay_and_balance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network)
    invoice_id = int(invoice["id"])  # type: ignore[arg-type]
    customer_id = int(network["customer"]["id"])  # type: ignore[arg-type]
    with pytest.raises(StateError):
        invoicing.record_payment(
            conn, actor=ACTOR, customer_id=customer_id, amount_cents=950,
            method="card", invoice_id=invoice_id,
        )
    invoicing.issue_invoice(conn, invoice_id, actor=ACTOR)
    with pytest.raises(ConflictError) as excinfo:
        invoicing.record_payment(
            conn, actor=ACTOR, customer_id=customer_id, amount_cents=951,
            method="card", invoice_id=invoice_id,
        )
    assert excinfo.value.code == "overpayment"
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=customer_id, amount_cents=400,
        method="card", invoice_id=invoice_id, reference="PAY-1",
    )
    partial = get_record(conn, get_entity("invoice"), invoice_id)
    assert partial["status"] == "issued"
    assert partial["paid_cents"] == 400
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=customer_id, amount_cents=550,
        method="bank_transfer", invoice_id=invoice_id, reference="PAY-2",
    )
    paid = get_record(conn, get_entity("invoice"), invoice_id)
    assert paid["status"] == "paid"
    customer = get_record(conn, get_entity("customer"), customer_id)
    assert customer["balance_cents"] == 0


def test_refund_reverses_exactly(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network)
    invoice_id = int(invoice["id"])  # type: ignore[arg-type]
    customer_id = int(network["customer"]["id"])  # type: ignore[arg-type]
    invoicing.issue_invoice(conn, invoice_id, actor=ACTOR)
    payment = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=customer_id, amount_cents=950,
        method="wallet", invoice_id=invoice_id,
    )
    refunded = invoicing.refund_payment(conn, int(payment["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert refunded["status"] == "refunded"
    invoice_after = get_record(conn, get_entity("invoice"), invoice_id)
    assert invoice_after["status"] == "issued"
    assert invoice_after["paid_cents"] == 0
    customer = get_record(conn, get_entity("customer"), customer_id)
    assert customer["balance_cents"] == 950
    with pytest.raises(StateError):
        invoicing.refund_payment(conn, int(payment["id"]), actor=ACTOR)  # type: ignore[arg-type]


def test_void_releases_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network)
    invoicing.void_invoice(conn, int(invoice["id"]), actor=ACTOR)  # type: ignore[arg-type]
    rebilled = _invoice(conn, network)
    assert rebilled["session_count"] == 1
    assert rebilled["total_cents"] == 950


def test_void_refused_after_payment(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network)
    invoice_id = int(invoice["id"])  # type: ignore[arg-type]
    invoicing.issue_invoice(conn, invoice_id, actor=ACTOR)
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=int(network["customer"]["id"]),  # type: ignore[arg-type]
        amount_cents=100, method="cash", invoice_id=invoice_id,
    )
    with pytest.raises(ConflictError):
        invoicing.void_invoice(conn, invoice_id, actor=ACTOR)


def test_overdue_sweep_and_statement(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _completed(conn, network)
    invoice = _invoice(conn, network, due_days=5)
    invoicing.issue_invoice(conn, int(invoice["id"]), actor=ACTOR)  # type: ignore[arg-type]
    result = invoicing.sweep_overdue_invoices(
        conn, actor=ACTOR, today=date(2027, 1, 10))
    assert result["overdue"] == 1
    statement = invoicing.customer_statement(
        conn, int(network["customer"]["id"]))  # type: ignore[arg-type]
    assert statement["completed_sessions"] == 1
    assert statement["energy_mwh"] == 20_000_000
    assert statement["outstanding_cents"] == 950
    assert statement["overdue_invoices"] == 1
    assert statement["balance_cents"] == 950


def test_payment_validation(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    customer_id = int(network["customer"]["id"])  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        invoicing.record_payment(conn, actor=ACTOR, customer_id=customer_id,
                                 amount_cents=0, method="card")
    other = make(conn, "customer")
    _completed(conn, network)
    invoice = _invoice(conn, network)
    invoicing.issue_invoice(conn, int(invoice["id"]), actor=ACTOR)  # type: ignore[arg-type]
    with pytest.raises(ConflictError):
        invoicing.record_payment(
            conn, actor=ACTOR, customer_id=int(other["id"]), amount_cents=10,  # type: ignore[arg-type]
            method="card", invoice_id=int(invoice["id"]),  # type: ignore[arg-type]
        )
