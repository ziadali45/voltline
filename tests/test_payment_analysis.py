"""Payment analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, make
from voltline.domain import invoicing, payment_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_payment_method_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    mix_customer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=mix_customer,
                             amount_cents=1000, method="card",
                             received_at=datetime(2026, 12, 5, 9, tzinfo=UTC))
    invoicing.record_payment(conn, actor=ACTOR, method="wallet",
                             customer_id=mix_customer, amount_cents=300,
                             received_at=datetime(2026, 12, 6, 9, tzinfo=UTC))
    cash_payment = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=mix_customer, amount_cents=200, method="cash",
        received_at=datetime(2026, 12, 7, 9, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(cash_payment), actor=ACTOR)
    mix_report = payment_analysis.method_mix(conn, *DEC)
    mix_by_method = {row["method"]: row for row in mix_report["methods"]}
    assert mix_by_method["card"]["completed_cents"] == 1000
    assert mix_by_method["card"]["share_permille"] == 769
    assert mix_by_method["cash"]["refunded_cents"] == 200
    assert mix_by_method["cash"]["net_cents"] == -200
    assert mix_by_method["bank_transfer"]["payments"] == 0
    assert mix_report["completed_cents"] == 1300
    assert mix_report["net_cents"] == 1100
    assert mix_report["methods_in_use"] == 3


def test_payment_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    status_customer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=status_customer,
                             amount_cents=800, method="card", reference="BANK-REF-991",
                             received_at=datetime(2026, 12, 8, 10, tzinfo=UTC))
    invoicing.record_payment(conn, actor=ACTOR, method="wallet", amount_cents=400,
                             customer_id=status_customer,
                             received_at=datetime(2026, 12, 9, 10, tzinfo=UTC))
    refunded_one = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=status_customer, amount_cents=100,
        method="cash", reference="TILL-7",
        received_at=datetime(2026, 12, 10, 10, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(refunded_one), actor=ACTOR)
    status_report = payment_analysis.status_mix(conn, *DEC)
    by_status = {row["status"]: row for row in status_report["statuses"]}
    assert by_status["completed"]["amount_cents"] == 1200
    assert by_status["completed"]["referenced_permille"] == 500
    assert by_status["refunded"]["payments"] == 1
    assert by_status["pending"]["payments"] == 0
    assert by_status["failed"]["amount_cents"] == 0
    assert status_report["referenced"] == 2
    assert "BANK-REF-991" not in str(status_report)
    assert "TILL-7" not in str(status_report)


def test_customer_payments_ranking(network: dict[str, Record],
                                   conn: sqlite3.Connection) -> None:
    payer_customer = rid(network["customer"])
    big_payer = make(conn, "customer", name="Big Payer")
    make(conn, "customer", name="Silent Account")
    invoicing.record_payment(conn, actor=ACTOR, customer_id=payer_customer,
                             amount_cents=900, method="card",
                             received_at=datetime(2026, 12, 11, 8, tzinfo=UTC))
    small_refund = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=payer_customer, amount_cents=50,
        method="cash", received_at=datetime(2026, 12, 12, 8, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(small_refund), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, method="bank_transfer",
                             customer_id=rid(big_payer), amount_cents=2000,
                             received_at=datetime(2026, 12, 13, 8, tzinfo=UTC))
    payer_report = payment_analysis.customer_payments(conn, *DEC)
    payer_lead = payer_report["customers"][0]
    assert payer_lead["customer_name"] == "Big Payer"
    assert payer_lead["net_cents"] == 2000
    assert payer_report["customers"][1]["net_cents"] == 850
    assert payer_report["customers"][1]["methods"] == 2
    assert payer_report["silent_customers"] == 1
    assert payer_report["paying_customers"] == 2
    assert payer_report["customer_count"] == 3
