"""Cross-billing reports: invoices, payments and settlements joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make, start_session
from voltline.domain import accounts, charging, cross_billing, invoicing, roaming
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_invoice_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    invpay_invoice = issued_invoice(conn, network, day=9)
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=950,
         method="card", status="completed",
         received_at="2026-12-12T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=200,
         method="wallet", status="failed",
         received_at="2026-12-13T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(invpay_invoice), amount_cents=100,
         method="card", status="refunded",
         received_at="2026-12-14T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=300, method="cash", status="completed",
         received_at="2026-12-15T12:00:00Z")
    report = cross_billing.invoice_status_payments(conn, *DEC)
    by_invpay = {row["invoice_status"]: row for row in report["statuses"]}
    assert by_invpay['issued']["payments"] == 3
    assert by_invpay['issued']["completed"] == 1
    assert by_invpay['issued']["failed"] == 1
    assert by_invpay['issued']["refunded"] == 1
    assert by_invpay['issued']["completed_cents"] == 950
    assert by_invpay['issued']["completion_permille"] == 333
    assert by_invpay['issued']["refund_permille"] == 333
    assert by_invpay['issued']["average_completed_milli_cents"] == 950000
    assert by_invpay['unlinked']["payments"] == 1
    assert by_invpay['unlinked']["completed_cents"] == 300
    assert report["payments"] == 4
    assert report["completed_cents"] == 1250


def test_payment_method_invoice_linkage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paylink_invoice = issued_invoice(conn, network, day=8)
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(paylink_invoice), amount_cents=950,
         method="card", status="completed",
         received_at="2026-12-11T09:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         invoice_id=rid(paylink_invoice), amount_cents=200,
         method="card", status="failed",
         received_at="2026-12-11T10:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=300, method="wallet", status="completed",
         received_at="2026-12-12T09:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]),
         amount_cents=100, method="cash", status="refunded",
         received_at="2026-12-12T10:00:00Z")
    report = cross_billing.payment_method_invoice_linkage(conn, *DEC)
    by_paylink = {row["method"]: row for row in report["methods"]}
    assert by_paylink['card']["payments"] == 2
    assert by_paylink['card']["linked"] == 2
    assert by_paylink['card']["linked_permille"] == 1000
    assert by_paylink['card']["failure_permille"] == 500
    assert by_paylink['card']["amount_cents"] == 1150
    assert by_paylink['card']["average_amount_milli_cents"] == 575000
    assert by_paylink['wallet']["unlinked"] == 1
    assert by_paylink['cash']["payments"] == 1
    assert by_paylink['bank_transfer']["payments"] == 0
    assert report["payments"] == 4
    assert report["unlinked"] == 2
    assert report["amount_cents"] == 1550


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
    by_custinv = {row["customer_status"]: row for row in report["statuses"]}
    assert by_custinv['active']["customers"] == 1
    assert by_custinv['active']["invoices"] == 1
    assert by_custinv['active']["issued"] == 1
    assert by_custinv['active']["total_cents"] == 950
    assert by_custinv['active']["outstanding_cents"] == 950
    assert by_custinv['active']["collection_permille"] == 0
    assert by_custinv['suspended']["customers"] == 1
    assert by_custinv['suspended']["invoices"] == 1
    assert by_custinv['suspended']["issued"] == 0
    assert by_custinv['suspended']["total_cents"] == 950
    assert by_custinv['closed']["customers"] == 0
    assert by_custinv['closed']["invoices"] == 0
    assert report["invoices"] == 2
    assert report["total_cents"] == 1900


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
    by_parset = {row["partner_status"]: row for row in report["statuses"]}
    assert by_parset['active']["partners"] == 1
    assert by_parset['active']["settlements"] == 1
    assert by_parset['active']["gross_cents"] == 950
    assert by_parset['active']["commission_cents"] == 95
    assert by_parset['active']["net_cents"] == 855
    assert by_parset['active']["commission_permille"] == 100
    assert by_parset['active']["session_count"] == 1
    assert by_parset['suspended']["partners"] == 1
    assert by_parset['suspended']["settlements"] == 0
    assert by_parset['terminated']["partners"] == 0
    assert report["settlements"] == 1
    assert report["net_cents"] == 855


def test_tariff_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    tarstat_retired = make(
        conn, "tariff", status="active",
        energy_rate_cents_per_kwh=45, session_fee_cents=50)
    tarstat_session = start_session(
        conn, network, tariff_id=rid(tarstat_retired),
        started_at=datetime(2026, 12, 11, 10, tzinfo=UTC))
    charging.stop_session(
        conn, rid(tarstat_session), actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 11, 11, tzinfo=UTC))
    # Priced while active, retired afterwards.
    conn.execute("UPDATE tariffs SET status = 'retired'"
                 " WHERE id = ?", (rid(tarstat_retired),))
    make(conn, "tariff", status="draft",
         energy_rate_cents_per_kwh=60, session_fee_cents=0)
    report = cross_billing.tariff_status_sessions(conn, *DEC)
    by_tarstat = {row["tariff_status"]: row for row in report["statuses"]}
    assert by_tarstat['active']["tariffs"] == 1
    assert by_tarstat['active']["sessions"] == 1
    assert by_tarstat['active']["amount_cents"] == 950
    assert by_tarstat['active']["session_share_permille"] == 500
    assert by_tarstat['retired']["tariffs"] == 1
    assert by_tarstat['retired']["sessions"] == 1
    assert by_tarstat['retired']["energy_mwh"] == 20000000
    assert by_tarstat['draft']["tariffs"] == 1
    assert by_tarstat['draft']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["amount_cents"] == 1900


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
        received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    report = cross_billing.customer_balance_band_invoices(conn, *DEC)
    by_balband = {row["balance_band"]: row for row in report["bands"]}
    assert by_balband['settled']["customers"] == 1
    assert by_balband['settled']["invoices"] == 1
    assert by_balband['settled']["paid_cents"] == 950
    assert by_balband['settled']["collection_permille"] == 1000
    assert by_balband['under_10']["customers"] == 1
    assert by_balband['under_10']["invoices"] == 1
    assert by_balband['under_10']["outstanding_cents"] == 950
    assert by_balband['under_10']["outstanding_share_permille"] == 1000
    assert by_balband['100_plus']["customers"] == 0
    assert report["invoices"] == 2
    assert report["paid_cents"] == 950
