"""Cross-money reports: billing joined to accounts. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make, start_session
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
            received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    invbal_drafter = make(conn, "customer", email="draft8@example.com")
    completed_session(conn, network, day=10, customer=invbal_drafter)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invbal_drafter),
            period_start=DEC[0], period_end=DEC[1])
    report = cross_money.invoice_status_customer_balance(conn, *DEC)
    by_invbal = {row["invoice_status"]: row for row in report["statuses"]}
    assert by_invbal['issued']["invoices"] == 1
    assert by_invbal['issued']["total_cents"] == 950
    assert by_invbal['issued']["owing_customers"] == 1
    assert by_invbal['paid']["invoices"] == 1
    assert by_invbal['paid']["paid_cents"] == 950
    assert by_invbal['paid']["collection_permille"] == 1000
    assert by_invbal['draft']["invoices"] == 1
    assert by_invbal['draft']["outstanding_cents"] == 950
    assert by_invbal['overdue']["invoices"] == 0
    assert report["invoices"] == 3


def test_payment_status_method_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paystat_invoice = issued_invoice(conn, network, day=8)
    make(conn, "payment", customer_id=rid(network["customer"]),
            invoice_id=rid(paystat_invoice), amount_cents=950, method="card",
            status="completed", received_at="2026-12-12T09:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=200,
            method="wallet", status="failed", received_at="2026-12-12T10:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=100,
            method="cash", status="refunded", received_at="2026-12-13T09:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=300,
            method="bank_transfer", status="pending", received_at="2026-12-13T10:00:00Z")
    report = cross_money.payment_status_method_customers(conn, *DEC)
    by_paystat = {row["payment_status"]: row for row in report["statuses"]}
    assert by_paystat['completed']["payments"] == 1
    assert by_paystat['completed']["amount_cents"] == 950
    assert by_paystat['completed']["linked"] == 1
    assert by_paystat['completed']["card_permille"] == 1000
    assert by_paystat['failed']["payments"] == 1
    assert by_paystat['failed']["unlinked"] == 1
    assert by_paystat['refunded']["payments"] == 1
    assert by_paystat['pending']["payments"] == 1
    assert by_paystat['pending']["amount_cents"] == 300
    assert report["payments"] == 4
    assert report["amount_cents"] == 1550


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
    by_setstat = {row["settlement_status"]: row for row in report["statuses"]}
    assert by_setstat['draft']["settlements"] == 1
    assert by_setstat['draft']["gross_cents"] == 950
    assert by_setstat['draft']["commission_cents"] == 95
    assert by_setstat['draft']["net_cents"] == 855
    assert by_setstat['draft']["max_commission_bps"] == 1000
    assert by_setstat['disputed']["settlements"] == 1
    assert by_setstat['disputed']["max_commission_bps"] == 2500
    assert by_setstat['issued']["settlements"] == 0
    assert report["settlements"] == 2


def test_customer_credit_limit_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=950,
            method="card", status="completed", received_at="2026-12-12T11:00:00Z")
    credpay_zero = make(conn, "customer", credit_limit_cents=0, email="zero8@example.com")
    make(conn, "payment", customer_id=rid(credpay_zero), amount_cents=200, method="wallet",
            status="failed", received_at="2026-12-12T12:00:00Z")
    make(conn, "customer", credit_limit_cents=10_000, email="mid8@example.com")
    report = cross_money.customer_credit_limit_band_payments(conn, *DEC)
    by_credpay = {row["credit_band"]: row for row in report["bands"]}
    assert by_credpay['200_plus']["customers"] == 1
    assert by_credpay['200_plus']["payments"] == 1
    assert by_credpay['200_plus']["completed_cents"] == 950
    assert by_credpay['zero']["customers"] == 1
    assert by_credpay['zero']["payments"] == 1
    assert by_credpay['zero']["failed"] == 1
    assert by_credpay['zero']["failure_permille"] == 1000
    assert by_credpay['50_to_199']["customers"] == 1
    assert by_credpay['50_to_199']["payments"] == 0
    assert report["payments"] == 2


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
            received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    report = cross_money.invoice_due_band_customers(conn, date(2026, 12, 20))
    by_dueband = {row["due_band"]: row for row in report["bands"]}
    assert by_dueband['later']["invoices"] == 1
    assert by_dueband['later']["total_cents"] == 950
    assert by_dueband['overdue_by_date']["invoices"] == 1
    assert by_dueband['overdue_by_date']["outstanding_cents"] == 950
    assert by_dueband['closed']["invoices"] == 1
    assert by_dueband['closed']["paid_cents"] == 950
    assert by_dueband['due_within_14']["invoices"] == 0
    assert report["invoices"] == 3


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
    by_partcur = {row["settlement_currency"]: row for row in report["currencies"]}
    assert by_partcur['EUR']["partners"] == 1
    assert by_partcur['EUR']["sessions"] == 1
    assert by_partcur['EUR']["amount_cents"] == 950
    assert by_partcur['USD']["partners"] == 1
    assert by_partcur['USD']["sessions"] == 1
    assert by_partcur['USD']["energy_mwh"] == 10000000
    assert by_partcur['USD']["amount_cents"] == 500
    assert by_partcur['GBP']["partners"] == 1
    assert by_partcur['GBP']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["partners"] == 3
