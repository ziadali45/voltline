"""Payment analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, issued_invoice, make
from voltline.domain import invoicing, payment_analysis, payment_patterns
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


def test_payment_allocation_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    alloc_customer = rid(network["customer"])
    alloc_invoice = issued_invoice(conn, network, day=14)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=alloc_customer,
                             amount_cents=950, method="card",
                             invoice_id=rid(alloc_invoice),
                             received_at=datetime(2026, 12, 15, 9, tzinfo=UTC))
    invoicing.record_payment(conn, actor=ACTOR, method="wallet", amount_cents=250,
                             customer_id=alloc_customer,
                             received_at=datetime(2026, 12, 16, 9, tzinfo=UTC))
    alloc_refund = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=alloc_customer, amount_cents=75,
        method="cash", received_at=datetime(2026, 12, 17, 9, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(alloc_refund), actor=ACTOR)
    alloc_report = payment_analysis.allocation_profile(conn, *DEC)
    alloc_by_label = {row["allocation"]: row for row in alloc_report["allocations"]}
    assert alloc_by_label["allocated"]["amount_cents"] == 950
    assert alloc_by_label["allocated"]["share_permille"] == 792
    assert alloc_by_label["allocated"]["invoices"] == 1
    assert alloc_by_label["unallocated"]["amount_cents"] == 250
    assert alloc_report["completed_cents"] == 1200
    assert alloc_report["refunded_cents"] == 75


def test_payment_daily_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    daily_customer = rid(network["customer"])
    invoicing.record_payment(conn, actor=ACTOR, customer_id=daily_customer,
                             amount_cents=600, method="card",
                             received_at=datetime(2026, 12, 3, 9, tzinfo=UTC))
    daily_refund = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=daily_customer, amount_cents=400,
        method="wallet", received_at=datetime(2026, 12, 3, 10, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(daily_refund), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, method="cash", amount_cents=250,
                             customer_id=daily_customer,
                             received_at=datetime(2026, 12, 5, 12, tzinfo=UTC))
    daily_report = payment_patterns.daily_profile(conn, date(2026, 12, 1),
                                                  date(2026, 12, 7))
    daily_by_day = {row["received_day"]: row for row in daily_report["days"]}
    assert len(daily_report["days"]) == 7
    assert daily_by_day["2026-12-03"]["net_cents"] == 200
    assert daily_by_day["2026-12-04"]["completed_cents"] == 0
    assert daily_by_day["2026-12-05"]["cumulative_net_cents"] == 450
    assert daily_report["active_days"] == 2
    assert daily_report["peak_day"] == "2026-12-03"
    assert daily_report["net_cents"] == 450


def test_payment_weekday_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pday_customer = rid(network["customer"])
    monday_received = datetime(2026, 12, 7, 10, tzinfo=UTC)
    invoicing.record_payment(conn, actor=ACTOR, method="card", amount_cents=600,
                             customer_id=pday_customer, received_at=monday_received)
    weekend_refund = invoicing.record_payment(
        conn, actor=ACTOR, customer_id=pday_customer, amount_cents=250,
        method="wallet", received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    invoicing.refund_payment(conn, rid(weekend_refund), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, method="cash", amount_cents=100,
                             customer_id=pday_customer,
                             received_at=datetime(2026, 12, 14, 9, tzinfo=UTC))
    pday_report = payment_patterns.weekday_profile(conn, *DEC)
    pday_by_label = {row["weekday"]: row for row in pday_report["weekdays"]}
    assert pday_by_label["monday"]["payments"] == 2
    assert pday_by_label["monday"]["net_cents"] == 700
    assert pday_by_label["monday"]["methods"] == 2
    assert pday_by_label["saturday"]["refunded_cents"] == 250
    assert pday_by_label["saturday"]["net_cents"] == -250
    assert pday_by_label["sunday"]["payments"] == 0
    assert pday_report["busiest_weekday"] == "monday"
    assert pday_report["net_cents"] == 450
