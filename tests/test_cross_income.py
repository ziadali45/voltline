"""Cross-income reports: billing periods and partners. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import ACTOR, DEC, completed_session, issued_invoice, make
from voltline.domain import cross_income, invoicing, roaming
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


def test_settlement_due_band_partners(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    setdue_partner = make(conn, "roaming_partner", status="active", commission_bps=1000,
            settlement_currency="EUR")
    completed_session(conn, network, day=9, partner=setdue_partner, external_id="EXT-DUE-1")
    roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(setdue_partner),
            period_start=DEC[0], period_end=DEC[1])
    setdue_rival = make(conn, "roaming_partner", status="active", commission_bps=2500,
            settlement_currency="USD")
    make(conn, "settlement", roaming_partner_id=rid(setdue_rival), period_start="2026-11-01",
            period_end="2026-11-30", status="disputed", due_on="2026-12-10")
    setdue_third = make(conn, "roaming_partner", status="suspended", commission_bps=900,
            settlement_currency="GBP")
    make(conn, "settlement", roaming_partner_id=rid(setdue_third), period_start="2026-11-01",
            period_end="2026-11-30", status="paid", due_on="2026-12-25")
    report = cross_income.settlement_due_band_partners(conn, date(2026, 12, 20))
    by_setdue = {row["due_band"]: row for row in report["bands"]}
    assert by_setdue['later']["settlements"] == 1
    assert by_setdue['later']["gross_cents"] == 950
    assert by_setdue['later']["net_cents"] == 855
    assert by_setdue['overdue_by_date']["settlements"] == 1
    assert by_setdue['overdue_by_date']["disputed"] == 1
    assert by_setdue['closed']["settlements"] == 1
    assert by_setdue['due_within_14']["settlements"] == 0
    assert report["settlements"] == 3


def test_customer_balance_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=950,
            method="card", status="completed", received_at="2026-12-12T11:00:00Z")
    balpay_owing = make(conn, "customer", email="owing10@example.com")
    completed_session(conn, network, day=11, customer=balpay_owing)
    make(conn, "payment", customer_id=rid(balpay_owing), amount_cents=200, method="wallet",
            status="failed", received_at="2026-12-12T12:00:00Z")
    make(conn, "customer", email="quiet10@example.com")
    report = cross_income.customer_balance_band_payments(conn, *DEC)
    by_balpay = {row["balance_band"]: row for row in report["bands"]}
    assert by_balpay['settled']["customers"] == 2
    assert by_balpay['settled']["payments"] == 1
    assert by_balpay['settled']["completed_cents"] == 950
    assert by_balpay['under_10']["customers"] == 1
    assert by_balpay['under_10']["payments"] == 1
    assert by_balpay['under_10']["failed"] == 1
    assert by_balpay['under_10']["failure_permille"] == 1000
    assert by_balpay['100_plus']["customers"] == 0
    assert report["payments"] == 2


def test_roaming_partner_status_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partstat_active = make(conn, "roaming_partner", status="active", commission_bps=1000,
            settlement_currency="EUR")
    completed_session(conn, network, day=10, partner=partstat_active, external_id="EXT-ACT-1")
    partstat_gone = make(conn, "roaming_partner", status="active", commission_bps=1500,
            settlement_currency="USD")
    completed_session(conn, network, day=12, partner=partstat_gone, external_id="EXT-GONE-1",
            end_meter=11_000_000)
    # Sold while active, terminated afterwards.
    conn.execute("UPDATE roaming_partners" " SET status = 'terminated' WHERE id = ?",
            (rid(partstat_gone),))
    make(conn, "roaming_partner", status="suspended", commission_bps=900,
            settlement_currency="GBP")
    report = cross_income.roaming_partner_status_sessions(conn, *DEC)
    by_partstat = {row["partner_status"]: row for row in report["statuses"]}
    assert by_partstat['active']["partners"] == 1
    assert by_partstat['active']["sessions"] == 1
    assert by_partstat['active']["amount_cents"] == 950
    assert by_partstat['terminated']["partners"] == 1
    assert by_partstat['terminated']["sessions"] == 1
    assert by_partstat['terminated']["energy_mwh"] == 10000000
    assert by_partstat['suspended']["partners"] == 1
    assert by_partstat['suspended']["sessions"] == 0
    assert report["sessions"] == 2


def test_invoice_customer_credit_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=8)
    credinv_zero = make(conn, "customer", credit_limit_cents=0, email="zeroinv@example.com")
    completed_session(conn, network, day=9, customer=credinv_zero)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(credinv_zero),
            period_start=DEC[0], period_end=DEC[1])
    make(conn, "customer", credit_limit_cents=10_000, email="midinv@example.com")
    report = cross_income.invoice_customer_credit_band(conn, *DEC)
    by_credinv = {row["credit_band"]: row for row in report["bands"]}
    assert by_credinv['200_plus']["customers"] == 1
    assert by_credinv['200_plus']["invoices"] == 1
    assert by_credinv['200_plus']["issued"] == 1
    assert by_credinv['200_plus']["total_cents"] == 950
    assert by_credinv['zero']["customers"] == 1
    assert by_credinv['zero']["invoices"] == 1
    assert by_credinv['zero']["issued"] == 0
    assert by_credinv['50_to_199']["customers"] == 1
    assert by_credinv['50_to_199']["invoices"] == 0
    assert report["invoices"] == 2
