"""Finance insights over seeded sessions, invoices and settlements."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, generated_invoice, make
from voltline.domain import billing_insights, charging, finance_insights, invoicing, roaming
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _pay(conn: sqlite3.Connection, customer: Record, amount: int, method: str,
         day: int, reference: str) -> Record:
    return invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(customer), amount_cents=amount,
        method=method, reference=reference,
        received_at=datetime(2026, 12, day, 9, 0, tzinfo=UTC))


def _tariff_session(conn: sqlite3.Connection, network: dict[str, Record],
                    customer: Record, tariff: Record, day: int) -> Record:
    started = charging.start_session(
        conn, actor=ACTOR, tariff_id=rid(tariff),
        connector_id=rid(network["connector"]), customer_id=rid(customer),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, day, 10, 0, tzinfo=UTC))
    return charging.stop_session(
        conn, rid(started), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, day, 11, 0, tzinfo=UTC))


def test_revenue_recognition(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    direct = completed_session(conn, network, day=10)
    assert direct["amount_cents"] == 950
    generated_invoice(conn, network)
    revenue_partner = make(conn, "roaming_partner")
    completed_session(conn, network, day=11, partner=revenue_partner,
                      external_id="EXT-REV-1")
    euro_tariff = make(conn, "tariff", currency="EUR", tax_bps=1000)
    euro_customer = make(conn, "customer")
    euro_session = _tariff_session(conn, network, euro_customer, euro_tariff, 12)
    assert euro_session["amount_cents"] == 1045
    assert euro_session["tax_cents"] == 95
    _pay(conn, network["customer"], 500, "card", 15, "REV-PAY-1")
    refunded = _pay(conn, network["customer"], 200, "wallet", 16, "REV-PAY-2")
    invoicing.refund_payment(conn, rid(refunded), actor=ACTOR)
    report = finance_insights.revenue_recognition(conn, *DEC)
    by_currency = {row["currency"]: row for row in report["by_currency"]}
    assert by_currency["USD"]["sessions"] == 2
    assert by_currency["USD"]["gross_cents"] == 1900
    assert by_currency["USD"]["roaming_cents"] == 950
    assert by_currency["USD"]["uninvoiced_sessions"] == 1
    assert by_currency["EUR"]["gross_cents"] == 1045
    assert by_currency["EUR"]["tax_cents"] == 95
    assert by_currency["EUR"]["net_cents"] == 950
    assert report["sessions"] == 3
    assert report["gross_cents"] == 2945
    assert report["net_cents"] == 2850
    assert report["uninvoiced_cents"] == 1995
    assert report["cash_received_cents"] == 500
    assert report["refunded_receipts_cents"] == 200
    assert report["net_cash_cents"] == 300


def test_payment_method_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=9)
    payer = network["customer"]
    _pay(conn, payer, 500, "card", 11, "MIX-CARD-1")
    _pay(conn, payer, 300, "bank_transfer", 12, "MIX-BANK-1")
    wallet = _pay(conn, payer, 200, "wallet", 13, "MIX-WALLET-1")
    invoicing.refund_payment(conn, rid(wallet), actor=ACTOR)
    make(conn, "payment", customer_id=rid(payer), amount_cents=100,
         method="cash", status="pending", reference="MIX-CASH-1",
         received_at="2026-12-14T09:00:00Z")
    make(conn, "payment", customer_id=rid(payer), amount_cents=50,
         method="card", status="failed", reference="MIX-CARD-2",
         received_at="2026-12-14T10:00:00Z")
    mix = finance_insights.payment_method_mix(conn, *DEC)
    by_method = {row["method"]: row for row in mix["methods"]}
    assert mix["completed_cents"] == 800
    assert mix["completed_count"] == 2
    assert mix["refunded_cents"] == 200
    assert mix["pending_count"] == 1
    assert mix["failed_count"] == 1
    assert by_method["card"]["share_permille"] == 625
    assert by_method["card"]["average_completed_milli_cents"] == 500_000
    assert by_method["card"]["failed_count"] == 1
    assert by_method["bank_transfer"]["share_permille"] == 375
    assert by_method["wallet"]["refunded_cents"] == 200
    assert by_method["wallet"]["share_permille"] == 0
    assert by_method["cash"]["pending_count"] == 1


def test_refund_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=8)
    main_payer = network["customer"]
    card_refund = _pay(conn, main_payer, 400, "card", 11, "REF-CARD-1")
    wallet_refund = _pay(conn, main_payer, 200, "wallet", 12, "REF-WALLET-1")
    _pay(conn, main_payer, 600, "bank_transfer", 13, "REF-BANK-1")
    refund_other_payer = make(conn, "customer")
    other_refund = _pay(conn, refund_other_payer, 100, "card", 14, "REF-CARD-2")
    for refunded_payment in (card_refund, wallet_refund, other_refund):
        invoicing.refund_payment(conn, rid(refunded_payment), actor=ACTOR)
    audit = finance_insights.refund_audit(conn, *DEC)
    assert audit["refund_count"] == 3
    assert audit["refunded_cents"] == 700
    assert audit["completed_cents"] == 600
    assert audit["refund_rate_permille"] == 538
    assert audit["largest_refund"]["amount_cents"] == 400
    assert audit["largest_refund"]["reference"] == "REF-CARD-1"
    assert audit["repeat_customers"] == 1
    assert audit["invoices_affected"] == 0
    refund_methods = {row["method"]: row for row in audit["by_method"]}
    assert refund_methods["card"] == {"method": "card", "refunds": 2,
                                 "refunded_cents": 500}
    assert refund_methods["wallet"]["refunded_cents"] == 200
    assert audit["by_customer"][0]["refunded_cents"] == 600
    assert audit["by_customer"][0]["refunds"] == 2


def test_invoice_tax_reconciliation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=7)
    generated_invoice(conn, network, tax_bps=2000)
    taxed_tariff = make(conn, "tariff", currency="EUR", tax_bps=1000)
    carried_customer = make(conn, "customer")
    _tariff_session(conn, network, carried_customer, taxed_tariff, 11)
    invoicing.generate_invoice(conn, actor=ACTOR, period_start=DEC[0],
                               customer_id=rid(carried_customer),
                               period_end=DEC[1])
    void_customer = make(conn, "customer")
    voided = invoicing.generate_invoice(
        conn, actor=ACTOR, customer_id=rid(void_customer), period_end=DEC[1],
        period_start=DEC[0])
    invoicing.void_invoice(conn, rid(voided), actor=ACTOR)
    report = billing_insights.invoice_tax_reconciliation(conn, *DEC)
    by_rate = {row["tax_bps"]: row for row in report["by_tax_bps"]}
    assert by_rate[2000]["subtotal_cents"] == 950
    assert by_rate[2000]["tax_cents"] == 190
    assert by_rate[2000]["expected_tax_cents"] == 190
    assert by_rate[2000]["variance_cents"] == 0
    assert by_rate[0]["session_tax_cents"] == 95
    assert by_rate[0]["tax_cents"] == 95
    assert by_rate[0]["expected_tax_cents"] == 95
    assert report["invoices"] == 2
    assert report["subtotal_cents"] == 1900
    assert report["tax_cents"] == 285
    assert report["total_cents"] == 2185
    assert report["variance_cents"] == 0
    assert report["excluded_void"] == 1
    assert report["status_counts"] == {"draft": 2, "void": 1}


def test_settlement_currency_exposure(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    exposure_seeds = [
        (make(conn, "roaming_partner", commission_bps=1000,
              settlement_currency="USD"), "issued"),
        (make(conn, "roaming_partner", commission_bps=2000,
              settlement_currency="EUR"), "disputed"),
        (make(conn, "roaming_partner", commission_bps=500,
              settlement_currency="GBP"), "draft"),
        (make(conn, "roaming_partner", commission_bps=1000,
              settlement_currency="USD"), "paid"),
    ]
    for index, (partner, target) in enumerate(exposure_seeds):
        completed_session(conn, network, day=10 + index, partner=partner,
                          external_id=f"EXT-EXP-{index}")
        settlement = roaming.generate_settlement(
            conn, actor=ACTOR, partner_id=rid(partner), period_start=DEC[0],
            period_end=DEC[1], due_days=0)
        if target != "draft":
            roaming.set_settlement_status(
                conn, rid(settlement), "issued", actor=ACTOR)
        if target in ("disputed", "paid"):
            roaming.set_settlement_status(
                conn, rid(settlement), target, actor=ACTOR)
    exposure = billing_insights.settlement_currency_exposure(
        conn, date(2027, 1, 15))
    by_currency = {row["currency"]: row for row in exposure["by_currency"]}
    assert by_currency["USD"]["net_payable_cents"] == 855
    assert by_currency["USD"]["by_status"] == {"issued": 1}
    assert by_currency["EUR"]["net_payable_cents"] == 760
    assert by_currency["EUR"]["commission_cents"] == 190
    assert by_currency["GBP"]["net_payable_cents"] == 902
    assert by_currency["GBP"]["commission_cents"] == 48
    assert exposure["open_settlements"] == 3
    assert exposure["excluded_paid_or_cancelled"] == 1
    assert exposure["mixed_currency_net_cents"] == 2517
    assert exposure["mixed_currency_overdue_net_cents"] == 2517
    assert len(exposure["partners"]) == 3


def test_cash_collection_forecast(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    customers = [network["customer"]] + [make(conn, "customer")
                                         for _ in range(3)]
    invoices = []
    for index, (customer, due_days) in enumerate(
            zip(customers, (10, 25, 60, 5), strict=True)):
        completed_session(conn, network, day=10 + index, customer=customer)
        forecast_invoice = invoicing.generate_invoice(
            conn, actor=ACTOR, customer_id=rid(customer), period_start=DEC[0],
            period_end=DEC[1], due_days=due_days)
        invoicing.issue_invoice(conn, rid(forecast_invoice), actor=ACTOR)
        invoices.append(forecast_invoice)
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(customers[1]), amount_cents=475,
        method="card", invoice_id=rid(invoices[1]), reference="FC-PART-1",
        received_at=datetime(2027, 1, 5, 9, 0, tzinfo=UTC))
    invoicing.record_payment(
        conn, actor=ACTOR, customer_id=rid(customers[3]), amount_cents=950,
        method="bank_transfer", invoice_id=rid(invoices[3]),
        reference="FC-FULL-1",
        received_at=datetime(2027, 1, 6, 9, 0, tzinfo=UTC))
    forecast = billing_insights.cash_collection_forecast(
        conn, date(2027, 1, 20), horizon_days=30)
    buckets = {row["bucket"]: row for row in forecast["buckets"]}
    assert buckets["overdue"]["outstanding_cents"] == 950
    assert buckets["due_within_horizon"]["outstanding_cents"] == 475
    assert buckets["due_later"]["outstanding_cents"] == 950
    assert buckets["no_due_date"]["invoices"] == 0
    assert forecast["open_invoices"] == 3
    assert forecast["outstanding_cents"] == 2375
    assert forecast["historical_billed_cents"] == 3800
    assert forecast["historical_paid_cents"] == 1425
    assert forecast["historical_collection_permille"] == 375
    assert forecast["expected_collection_cents"] == 891
    assert forecast["horizon_end"] == "2027-02-19"
    with pytest.raises(ValidationError):
        billing_insights.cash_collection_forecast(
            conn, date(2027, 1, 20), horizon_days=366)
