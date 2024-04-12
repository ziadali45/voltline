"""Cross-billing reports: invoices, payments and settlements joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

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
from voltline.domain import accounts, charging, cross_billing, invoicing, roaming
from voltline.store import Record, rid


def test_invoice_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invpay_invoice = issued_invoice(conn, network, day=9)
    payment_for(conn, network, invoice_id=rid(invpay_invoice), amount_cents=950, method="card",
        status="completed", received_at="2026-12-12T12:00:00Z")
    payment_for(conn, network, invoice_id=rid(invpay_invoice), amount_cents=200, method="wallet",
        status="failed", received_at="2026-12-13T12:00:00Z")
    payment_for(conn, network, invoice_id=rid(invpay_invoice), amount_cents=100, method="card",
        status="refunded", received_at="2026-12-14T12:00:00Z")
    payment_for(conn, network, amount_cents=300, method="cash", status="completed",
        received_at="2026-12-15T12:00:00Z")
    report = cross_billing.invoice_status_payments(conn, *DEC)
    expect_rows(report, "statuses", "invoice_status", {
        "issued": {
            "payments": 3,
            "completed": 1,
            "failed": 1,
            "refunded": 1,
            "completed_cents": 950,
            "completion_permille": 333,
            "refund_permille": 333,
            "average_completed_milli_cents": 950000,
        },
        "unlinked": {"payments": 1, "completed_cents": 300},
    }, payments=4, completed_cents=1250)


def test_payment_method_invoice_linkage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paylink_invoice = issued_invoice(conn, network, day=8)
    payment_for(conn, network, invoice_id=rid(paylink_invoice), amount_cents=950, method="card",
        status="completed", received_at="2026-12-11T09:00:00Z")
    payment_for(conn, network, invoice_id=rid(paylink_invoice), amount_cents=200, method="card",
        status="failed", received_at="2026-12-11T10:00:00Z")
    payment_for(conn, network, amount_cents=300, method="wallet", status="completed",
        received_at="2026-12-12T09:00:00Z")
    payment_for(conn, network, amount_cents=100, method="cash", status="refunded",
        received_at="2026-12-12T10:00:00Z")
    report = cross_billing.payment_method_invoice_linkage(conn, *DEC)
    expect_rows(report, "methods", "method", {
        "card": {
            "payments": 2,
            "linked": 2,
            "linked_permille": 1000,
            "failure_permille": 500,
            "amount_cents": 1150,
            "average_amount_milli_cents": 575000,
        },
        "wallet": {"unlinked": 1},
        "cash": {"payments": 1},
        "bank_transfer": {"payments": 0},
    }, payments=4, unlinked=2, amount_cents=1550)


def test_customer_status_invoices(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=7)
    custinv_other = make(conn, "customer")
    completed_session(conn, network, day=8,
                      customer=custinv_other)
    invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(custinv_other),
        period_start=DEC[0], period_end=DEC[1])
    accounts.set_customer_status(
        conn, rid(custinv_other), "suspended", actor=ACTOR)
    report = cross_billing.customer_status_invoices(conn, *DEC)
    expect_rows(report, "statuses", "customer_status", {
        "active": {
            "customers": 1,
            "invoices": 1,
            "issued": 1,
            "total_cents": 950,
            "outstanding_cents": 950,
            "collection_permille": 0,
        },
        "suspended": {"customers": 1, "invoices": 1, "issued": 0, "total_cents": 950},
        "closed": {"customers": 0, "invoices": 0},
    }, invoices=2, total_cents=1900)


def test_partner_status_settlements(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    parset_partner = make(
        conn, "roaming_partner", status="active",
        commission_bps=1000, settlement_currency="EUR")
    completed_session(conn, network, day=9,
                      partner=parset_partner)
    roaming.generate_settlement(
        conn, actor=ACTOR, partner_id=rid(parset_partner),
        period_start=DEC[0], period_end=DEC[1])
    make(conn, "roaming_partner", status="suspended",
         commission_bps=1500, settlement_currency="USD")
    report = cross_billing.partner_status_settlements(conn, *DEC)
    expect_rows(report, "statuses", "partner_status", {
        "active": {
            "partners": 1,
            "settlements": 1,
            "gross_cents": 950,
            "commission_cents": 95,
            "net_cents": 855,
            "commission_permille": 100,
            "session_count": 1,
        },
        "suspended": {"partners": 1, "settlements": 0},
        "terminated": {"partners": 0},
    }, settlements=1, net_cents=855)


def test_tariff_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    tarstat_retired = make(
        conn, "tariff", status="active",
        energy_rate_cents_per_kwh=45, session_fee_cents=50)
    tarstat_session = start_session(
        conn, network, tariff_id=rid(tarstat_retired),
        started_at=at(11, 10))
    charging.stop_session(
        conn, rid(tarstat_session), actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=at(11, 11))
    # Priced while active, retired afterwards.
    conn.execute("UPDATE tariffs SET status = 'retired'"
                 " WHERE id = ?", (rid(tarstat_retired),))
    make(conn, "tariff", status="draft",
         energy_rate_cents_per_kwh=60, session_fee_cents=0)
    report = cross_billing.tariff_status_sessions(conn, *DEC)
    expect_rows(report, "statuses", "tariff_status", {
        "active": {
            "tariffs": 1,
            "sessions": 1,
            "amount_cents": 950,
            "session_share_permille": 500,
        },
        "retired": {"tariffs": 1, "sessions": 1, "energy_mwh": 20000000},
        "draft": {"tariffs": 1, "sessions": 0},
    }, sessions=2, amount_cents=1900)


def test_customer_balance_band_invoices(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=6)
    balband_payer = make(conn, "customer")
    completed_session(conn, network, day=7,
                      customer=balband_payer)
    balband_invoice = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(balband_payer),
        period_start=DEC[0], period_end=DEC[1])
    invoicing.issue_invoice(
        conn, rid(balband_invoice), actor=ACTOR)
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(balband_payer),
        amount_cents=950, method="card",
        invoice_id=rid(balband_invoice),
        received_at=at(12, 12))
    report = cross_billing.customer_balance_band_invoices(conn, *DEC)
    expect_rows(report, "bands", "balance_band", {
        "settled": {
            "customers": 1,
            "invoices": 1,
            "paid_cents": 950,
            "collection_permille": 1000,
        },
        "under_10": {
            "customers": 1,
            "invoices": 1,
            "outstanding_cents": 950,
            "outstanding_share_permille": 1000,
        },
        "100_plus": {"customers": 0},
    }, invoices=2, paid_cents=950)
