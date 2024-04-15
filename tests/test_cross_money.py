"""Cross-money reports: billing joined to accounts. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    issued_invoice,
    make,
    payment_for,
    start_session,
)
from voltline.domain import charging, cross_money, invoicing, roaming
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_invoice_status_customer_balance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=8)
    invbal_payer = make(conn, "customer", email="payer8@example.com")
    completed_session(conn, network, day=9, customer=invbal_payer)
    invbal_paid = invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invbal_payer),
            period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(conn, rid(invbal_paid), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(invbal_payer),
            amount_cents=950, method="card", invoice_id=rid(invbal_paid),
            received_at=at(12, 12))
    invbal_drafter = make(conn, "customer", email="draft8@example.com")
    completed_session(conn, network, day=10, customer=invbal_drafter)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invbal_drafter),
            period_start=DEC[0], period_end=DEC[1])
    report = cross_money.invoice_status_customer_balance(conn, *DEC)
    expect_rows(report, "statuses", "invoice_status", {
        "issued": {"invoices": 1, "total_cents": 950, "owing_customers": 1},
        "paid": {"invoices": 1, "paid_cents": 950, "collection_permille": 1000},
        "draft": {"invoices": 1, "outstanding_cents": 950},
        "overdue": {"invoices": 0},
    }, invoices=3)


def test_payment_status_method_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paystat_invoice = issued_invoice(conn, network, day=8)
    payment_for(conn, network, invoice_id=rid(paystat_invoice), amount_cents=950, method="card",
        status="completed", received_at="2026-12-12T09:00:00Z")
    payment_for(conn, network, amount_cents=200, method="wallet", status="failed",
        received_at="2026-12-12T10:00:00Z")
    payment_for(conn, network, amount_cents=100, method="cash", status="refunded",
        received_at="2026-12-13T09:00:00Z")
    payment_for(conn, network, amount_cents=300, method="bank_transfer", status="pending",
        received_at="2026-12-13T10:00:00Z")
    report = cross_money.payment_status_method_customers(conn, *DEC)
    expect_rows(report, "statuses", "payment_status", {
        "completed": {"payments": 1, "amount_cents": 950, "linked": 1, "card_permille": 1000},
        "failed": {"payments": 1, "unlinked": 1},
        "refunded": {"payments": 1},
        "pending": {"payments": 1, "amount_cents": 300},
    }, payments=4, amount_cents=1550)


def test_settlement_status_partner_commission(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    setstat_partner = make(conn, "roaming_partner", status="active", commission_bps=1000,
            settlement_currency="EUR")
    completed_session(conn, network, day=9, partner=setstat_partner)
    roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(setstat_partner),
            period_start=DEC[0], period_end=DEC[1])
    setstat_rival = make(conn, "roaming_partner", status="active", commission_bps=2500,
            settlement_currency="USD")
    make(conn, "settlement", roaming_partner_id=rid(setstat_rival), period_start="2026-12-01",
            period_end="2026-12-31", status="disputed", due_on="2027-01-30")
    report = cross_money.settlement_status_partner_commission(conn, *DEC)
    expect_rows(report, "statuses", "settlement_status", {
        "draft": {
            "settlements": 1,
            "gross_cents": 950,
            "commission_cents": 95,
            "net_cents": 855,
            "max_commission_bps": 1000,
        },
        "disputed": {"settlements": 1, "max_commission_bps": 2500},
        "issued": {"settlements": 0},
    }, settlements=2)


def test_customer_credit_limit_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payment_for(conn, network, amount_cents=950, method="card", status="completed",
        received_at="2026-12-12T11:00:00Z")
    credpay_zero = make(conn, "customer", credit_limit_cents=0, email="zero8@example.com")
    make(conn, "payment", customer_id=rid(credpay_zero), amount_cents=200, method="wallet",
            status="failed", received_at="2026-12-12T12:00:00Z")
    make(conn, "customer", credit_limit_cents=10_000, email="mid8@example.com")
    report = cross_money.customer_credit_limit_band_payments(conn, *DEC)
    expect_rows(report, "bands", "credit_band", {
        "200_plus": {"customers": 1, "payments": 1, "completed_cents": 950},
        "zero": {"customers": 1, "payments": 1, "failed": 1, "failure_permille": 1000},
        "50_to_199": {"customers": 1, "payments": 0},
    }, payments=2)


def test_invoice_due_band_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=8)
    dueband_old = make(conn, "customer", email="old8@example.com")
    dueband_session = start_session(conn, network, customer_id=rid(dueband_old),
            started_at=datetime(2026, 11, 10, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(dueband_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 11, 10, 11, tzinfo=UTC))
    dueband_invoice = invoicing.generate_invoice(conn, actor=ACTOR,
            customer_id=rid(dueband_old), period_start=date(2026, 11, 1), period_end=date(2026,
            11, 30))
    invoicing.issue_invoice(conn, rid(dueband_invoice), actor=ACTOR)
    dueband_payer = make(conn, "customer", email="paid8@example.com")
    completed_session(conn, network, day=9, customer=dueband_payer)
    dueband_paid = invoicing.generate_invoice(conn, actor=ACTOR,
            customer_id=rid(dueband_payer), period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(conn, rid(dueband_paid), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(dueband_payer),
            amount_cents=950, method="card", invoice_id=rid(dueband_paid),
            received_at=at(12, 12))
    report = cross_money.invoice_due_band_customers(conn, date(2026, 12, 20))
    expect_rows(report, "bands", "due_band", {
        "later": {"invoices": 1, "total_cents": 950},
        "overdue_by_date": {"invoices": 1, "outstanding_cents": 950},
        "closed": {"invoices": 1, "paid_cents": 950},
        "due_within_14": {"invoices": 0},
    }, invoices=3)


def test_roaming_partner_currency_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partcur_euro = make(conn, "roaming_partner", status="active", commission_bps=1000,
            settlement_currency="EUR")
    completed_session(conn, network, day=10, partner=partcur_euro, external_id="EXT-EUR-1")
    partcur_dollar = make(conn, "roaming_partner", status="active", commission_bps=1200,
            settlement_currency="USD")
    completed_session(conn, network, day=13, partner=partcur_dollar, external_id="EXT-USD-1",
            end_meter=11_000_000)
    make(conn, "roaming_partner", status="suspended", commission_bps=900,
            settlement_currency="GBP")
    report = cross_money.roaming_partner_currency_sessions(conn, *DEC)
    expect_rows(report, "currencies", "settlement_currency", {
        "EUR": {"partners": 1, "sessions": 1, "amount_cents": 950},
        "USD": {"partners": 1, "sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
        "GBP": {"partners": 1, "sessions": 0},
    }, sessions=2, partners=3)
