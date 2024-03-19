"""Cross-income reports: billing periods and partners. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import ACTOR, DEC, completed_session, issued_invoice, make
from voltline.domain import cross_income, invoicing
from voltline.store import Record, rid


def test_invoice_period_length_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=8)
    invlen_weekly = make(conn, "customer", email="weekly10@example.com")
    completed_session(conn, network, day=9, customer=invlen_weekly)
    invlen_week_invoice = invoicing.generate_invoice(conn, actor=ACTOR,
            customer_id=rid(invlen_weekly), period_start=date(2026, 12, 7),
            period_end=date(2026, 12, 13))
    invoicing.issue_invoice(conn, rid(invlen_week_invoice), actor=ACTOR)
    report = cross_income.invoice_period_length_band_customers(conn, *DEC)
    by_invlen = {row["period_length_band"]: row for row in report["bands"]}
    assert by_invlen['1_to_4w']["invoices"] == 1
    assert by_invlen['1_to_4w']["total_cents"] == 950
    assert by_invlen['1_to_4w']["customers"] == 1
    assert by_invlen['under_1w']["invoices"] == 1
    assert by_invlen['under_1w']["total_cents"] == 950
    assert by_invlen['1_to_3m']["invoices"] == 0
    assert report["invoices"] == 2


def test_payment_method_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=950,
            method="card", status="completed", received_at="2026-12-12T09:00:00Z")
    paymeth_suspended = make(conn, "customer", status="suspended", email="held10@example.com")
    make(conn, "payment", customer_id=rid(paymeth_suspended), amount_cents=200,
            method="wallet", status="failed", received_at="2026-12-12T10:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=100,
            method="cash", status="refunded", received_at="2026-12-13T09:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=300,
            method="bank_transfer", status="pending", received_at="2026-12-13T10:00:00Z")
    report = cross_income.payment_method_customer_status(conn, *DEC)
    by_paymeth = {row["method"]: row for row in report["methods"]}
    assert by_paymeth['card']["payments"] == 1
    assert by_paymeth['card']["completed"] == 1
    assert by_paymeth['card']["completed_cents"] == 950
    assert by_paymeth['wallet']["payments"] == 1
    assert by_paymeth['wallet']["failed"] == 1
    assert by_paymeth['wallet']["suspended_customers"] == 1
    assert by_paymeth['cash']["refunded"] == 1
    assert by_paymeth['bank_transfer']["pending"] == 1
    assert report["payments"] == 4
