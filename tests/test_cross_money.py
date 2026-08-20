"""Cross-money reports: billing joined to accounts. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    generated_invoice,
    issued_invoice,
    make,
    payment_for,
    recorded_payment,
    settlement_for,
    start_session,
)
from voltline.domain import charging, cross_money, invoicing
from voltline.store import Record, rid


def test_invoice_status_customer_balance(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    invbal_payer = make(conn, "customer", email="payer8@example.com")
    completed_session(conn, network, day=9, customer=invbal_payer)
    invbal_paid = generated_invoice(conn, network, invbal_payer)
    invoicing.issue_invoice(conn, rid(invbal_paid), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(invbal_payer),
        amount_cents=950,
        method="card",
        invoice_id=rid(invbal_paid),
        received_at=at(12, 12),
    )
    invbal_drafter = make(conn, "customer", email="draft8@example.com")
    completed_session(conn, network, day=10, customer=invbal_drafter)
    generated_invoice(conn, network, invbal_drafter)
    report = cross_money.invoice_status_customer_balance(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "invoice_status",
        {
            "issued": {"invoices": 1, "total_cents": 950, "owing_customers": 1},
            "paid": {"invoices": 1, "paid_cents": 950, "collection_permille": 1000},
            "draft": {"invoices": 1, "outstanding_cents": 950},
            "overdue": {"invoices": 0},
        },
        invoices=3,
    )


def test_payment_status_method_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paystat_invoice = issued_invoice(conn, network, day=8)
    payment_for(
        conn,
        network,
        invoice_id=rid(paystat_invoice),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T09:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-12T10:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=100,
        method="cash",
        status="refunded",
        received_at="2026-12-13T09:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=300,
        method="bank_transfer",
        status="pending",
        received_at="2026-12-13T10:00:00Z",
    )
    report = cross_money.payment_status_method_customers(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "payment_status",
        {
            "completed": {"payments": 1, "amount_cents": 950, "linked": 1, "card_permille": 1000},
            "failed": {"payments": 1, "unlinked": 1},
            "refunded": {"payments": 1},
            "pending": {"payments": 1, "amount_cents": 300},
        },
        payments=4,
        amount_cents=1550,
    )


def test_settlement_status_partner_commission(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    setstat_partner = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=9, partner=setstat_partner)
    settlement_for(conn, setstat_partner)
    setstat_rival = make(
        conn, "roaming_partner", status="active", commission_bps=2500, settlement_currency="USD"
    )
    make(
        conn,
        "settlement",
        roaming_partner_id=rid(setstat_rival),
        period_start="2026-12-01",
        period_end="2026-12-31",
        status="disputed",
        due_on="2027-01-30",
    )
    report = cross_money.settlement_status_partner_commission(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "settlement_status",
        {
            "draft": {
                "settlements": 1,
                "gross_cents": 950,
                "commission_cents": 95,
                "net_cents": 855,
                "max_commission_bps": 1000,
            },
            "disputed": {"settlements": 1, "max_commission_bps": 2500},
            "issued": {"settlements": 0},
        },
        settlements=2,
    )


def test_customer_credit_limit_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T11:00:00Z",
    )
    credpay_zero = make(conn, "customer", credit_limit_cents=0, email="zero8@example.com")
    make(
        conn,
        "payment",
        customer_id=rid(credpay_zero),
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-12T12:00:00Z",
    )
    make(conn, "customer", credit_limit_cents=10_000, email="mid8@example.com")
    report = cross_money.customer_credit_limit_band_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "payments": 1, "completed_cents": 950},
            "zero": {"customers": 1, "payments": 1, "failed": 1, "failure_permille": 1000},
            "50_to_199": {"customers": 1, "payments": 0},
        },
        payments=2,
    )


def test_invoice_due_band_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    dueband_old = make(conn, "customer", email="old8@example.com")
    dueband_session = start_session(
        conn, network, customer_id=rid(dueband_old), started_at=at(10, 10, month=11)
    )
    charging.stop_session(
        conn,
        rid(dueband_session),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=at(10, 11, month=11),
    )
    dueband_invoice = generated_invoice(
        conn, network, dueband_old, period_start=date(2026, 11, 1), period_end=date(2026, 11, 30)
    )
    invoicing.issue_invoice(conn, rid(dueband_invoice), actor=ACTOR)
    dueband_payer = make(conn, "customer", email="paid8@example.com")
    completed_session(conn, network, day=9, customer=dueband_payer)
    dueband_paid = generated_invoice(conn, network, dueband_payer)
    invoicing.issue_invoice(conn, rid(dueband_paid), actor=ACTOR)
    recorded_payment(
        conn,
        network,
        950,
        customer_id=rid(dueband_payer),
        invoice_id=rid(dueband_paid),
        received_at=at(12, 12),
    )
    report = cross_money.invoice_due_band_customers(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "due_band",
        {
            "later": {"invoices": 1, "total_cents": 950},
            "overdue_by_date": {"invoices": 1, "outstanding_cents": 950},
            "closed": {"invoices": 1, "paid_cents": 950},
            "due_within_14": {"invoices": 0},
        },
        invoices=3,
    )


def test_roaming_partner_currency_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partcur_euro = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=10, partner=partcur_euro, external_id="EXT-EUR-1")
    partcur_dollar = make(
        conn, "roaming_partner", status="active", commission_bps=1200, settlement_currency="USD"
    )
    completed_session(
        conn, network, day=13, partner=partcur_dollar, external_id="EXT-USD-1", end_meter=11_000_000
    )
    make(conn, "roaming_partner", status="suspended", commission_bps=900, settlement_currency="GBP")
    report = cross_money.roaming_partner_currency_sessions(conn, *DEC)
    expect_rows(
        report,
        "currencies",
        "settlement_currency",
        {
            "EUR": {"partners": 1, "sessions": 1, "amount_cents": 950},
            "USD": {"partners": 1, "sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
            "GBP": {"partners": 1, "sessions": 0},
        },
        sessions=2,
        partners=3,
    )


def test_debt_case_status_customer_book(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(
        conn,
        "debt_case",
        customer_id=rid(network["customer"]),
        status="open",
        balance_cents=4200,
        opened_on="2026-12-05",
    )
    debtbook_suspended = make(conn, "customer", status="suspended", email="debtbook8@example.com")
    make(
        conn,
        "debt_case",
        customer_id=rid(debtbook_suspended),
        status="plan_agreed",
        balance_cents=2600,
        opened_on="2026-12-06",
    )
    report = cross_money.debt_case_status_customer_book(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "case_status",
        {
            "open": {
                "cases": 1,
                "balance_cents": 4200,
                "unclosed_cases": 1,
                "unrecovered_cents": 4200,
                "suspended_customers": 0,
            },
            "plan_agreed": {
                "cases": 1,
                "balance_cents": 2600,
                "unclosed_cases": 1,
                "suspended_permille": 1000,
            },
            "legal": {"cases": 0},
            "settled": {"cases": 0},
        },
        cases=2,
        balance_cents=6800,
        recovered_cents=0,
    )


def test_gift_card_status_load_redemption(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    giftbook_active = make(
        conn,
        "gift_card",
        code="GC-MONEY-1",
        status="active",
        issued_on="2026-11-15",
        expires_on="2027-06-30",
    )
    make(
        conn,
        "card_load",
        gift_card_id=rid(giftbook_active),
        status="applied",
        amount_cents=5000,
        loaded_on="2026-12-03",
    )
    make(
        conn,
        "card_load",
        gift_card_id=rid(giftbook_active),
        status="reversed",
        amount_cents=700,
        loaded_on="2026-12-04",
    )
    make(
        conn,
        "card_redemption",
        gift_card_id=rid(giftbook_active),
        customer_id=rid(network["customer"]),
        amount_cents=1250,
        redeemed_on="2026-12-05",
    )
    giftbook_frozen = make(
        conn,
        "gift_card",
        code="GC-MONEY-2",
        status="frozen",
        issued_on="2026-11-20",
        expires_on="2027-05-31",
    )
    make(
        conn,
        "card_load",
        gift_card_id=rid(giftbook_frozen),
        status="applied",
        amount_cents=3000,
        loaded_on="2026-12-06",
    )
    report = cross_money.gift_card_status_load_redemption(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "card_status",
        {
            "active": {
                "cards": 1,
                "loads": 1,
                "loaded_cents": 5000,
                "reversed_loads": 1,
                "redemptions": 1,
                "redeemed_cents": 1250,
                "redeeming_customers": 1,
                "redemption_permille": 250,
            },
            "frozen": {"cards": 1, "loaded_cents": 3000, "redemptions": 0, "redeemed_cents": 0},
            "exhausted": {"cards": 0},
            "expired": {"cards": 0},
        },
        cards=2,
        loaded_cents=8000,
        redeemed_cents=1250,
    )


def test_instalment_status_plan_debt(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    instbook_case = make(
        conn,
        "debt_case",
        customer_id=rid(network["customer"]),
        status="plan_agreed",
        balance_cents=9000,
        opened_on="2026-12-02",
    )
    instbook_plan = make(
        conn,
        "repayment_plan",
        debt_case_id=rid(instbook_case),
        status="active",
        instalment_count=3,
        instalment_cents=3000,
        starts_on="2026-12-05",
    )
    make(
        conn,
        "plan_instalment",
        repayment_plan_id=rid(instbook_plan),
        sequence=1,
        status="paid",
        amount_cents=3000,
        due_on="2026-12-05",
    )
    make(
        conn,
        "plan_instalment",
        repayment_plan_id=rid(instbook_plan),
        sequence=2,
        status="overdue",
        amount_cents=3000,
        due_on="2026-12-19",
    )
    make(
        conn,
        "plan_instalment",
        repayment_plan_id=rid(instbook_plan),
        sequence=3,
        status="due",
        amount_cents=3000,
        due_on="2027-01-02",
    )
    instbook_late = make(conn, "customer", status="suspended", email="instbook8@example.com")
    instbook_late_case = make(
        conn,
        "debt_case",
        customer_id=rid(instbook_late),
        status="plan_agreed",
        balance_cents=1500,
        opened_on="2026-12-03",
    )
    instbook_late_plan = make(
        conn,
        "repayment_plan",
        debt_case_id=rid(instbook_late_case),
        status="active",
        instalment_count=1,
        instalment_cents=1500,
        starts_on="2026-12-21",
    )
    make(
        conn,
        "plan_instalment",
        repayment_plan_id=rid(instbook_late_plan),
        sequence=1,
        status="overdue",
        amount_cents=1500,
        due_on="2026-12-21",
    )
    report = cross_money.instalment_status_plan_debt(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "instalment_status",
        {
            "paid": {"instalments": 1, "amount_cents": 3000, "plans": 1, "customers": 1},
            "overdue": {
                "instalments": 2,
                "amount_cents": 4500,
                "plans": 2,
                "cases": 2,
                "customers": 2,
                "suspended_customers": 1,
                "suspended_permille": 500,
            },
            "due": {"instalments": 0},
            "waived": {"instalments": 0},
        },
        instalments=3,
        amount_cents=7500,
        paid_cents=0,
    )


def test_credit_note_status_invoice_book(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    credbook_invoice = issued_invoice(conn, network, day=8)
    credbook_customer = rid(network["customer"])
    make(
        conn,
        "credit_note",
        invoice_id=rid(credbook_invoice),
        customer_id=credbook_customer,
        status="applied",
        amount_cents=200,
        reason="billing_error",
        issued_on="2026-12-10",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credbook_invoice),
        customer_id=credbook_customer,
        status="issued",
        amount_cents=150,
        reason="goodwill",
        issued_on="2026-12-11",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credbook_invoice),
        customer_id=credbook_customer,
        status="void",
        amount_cents=75,
        reason="tax_correction",
        issued_on="2026-12-12",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credbook_invoice),
        customer_id=credbook_customer,
        status="draft",
        amount_cents=999,
        reason="outage",
    )
    report = cross_money.credit_note_status_invoice_book(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "credit_status",
        {
            "applied": {
                "notes": 1,
                "amount_cents": 200,
                "invoices": 1,
                "customers": 1,
                "paid_invoices": 0,
                "amount_share_permille": 471,
            },
            "issued": {"notes": 1, "amount_cents": 150},
            "void": {"notes": 1, "amount_cents": 75},
            "draft": {"notes": 0},
        },
        notes=3,
        amount_cents=425,
    )


def test_refund_status_payment_book(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    refbook_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-09T09:00:00Z",
    )
    refbook_customer = rid(network["customer"])
    make(
        conn,
        "refund",
        payment_id=rid(refbook_card),
        customer_id=refbook_customer,
        status="processed",
        amount_cents=300,
        method="original",
        requested_at="2026-12-14T10:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(refbook_card),
        customer_id=refbook_customer,
        status="failed",
        amount_cents=120,
        method="card",
        requested_at="2026-12-15T10:00:00Z",
    )
    refbook_wallet = payment_for(
        conn,
        network,
        amount_cents=500,
        method="wallet",
        status="completed",
        received_at="2026-12-09T11:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(refbook_wallet),
        customer_id=refbook_customer,
        status="requested",
        amount_cents=500,
        method="wallet",
        requested_at="2026-12-15T12:00:00Z",
    )
    report = cross_money.refund_status_payment_book(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "refund_status",
        {
            "processed": {
                "refunds": 1,
                "amount_cents": 300,
                "payments": 1,
                "card_payments": 1,
                "card_permille": 1000,
                "invoice_linked": 0,
            },
            "failed": {"refunds": 1, "amount_cents": 120, "payments": 1, "card_payments": 1},
            "requested": {"refunds": 1, "amount_cents": 500, "card_payments": 0},
            "approved": {"refunds": 0},
            "rejected": {"refunds": 0},
        },
        refunds=3,
        amount_cents=920,
    )


def test_dispute_status_payment_exposure(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    dispbook_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-09T09:00:00Z",
    )
    dispbook_customer = rid(network["customer"])
    make(
        conn,
        "payment_dispute",
        payment_id=rid(dispbook_card),
        customer_id=dispbook_customer,
        status="opened",
        amount_cents=950,
        reason="fraudulent",
        opened_at="2026-12-12T10:00:00Z",
        evidence_due_at="2026-12-19T10:00:00Z",
    )
    dispbook_wallet = payment_for(
        conn,
        network,
        amount_cents=400,
        method="wallet",
        status="completed",
        received_at="2026-12-09T11:00:00Z",
    )
    make(
        conn,
        "payment_dispute",
        payment_id=rid(dispbook_wallet),
        customer_id=dispbook_customer,
        status="won",
        amount_cents=400,
        reason="duplicate",
        opened_at="2026-12-13T10:00:00Z",
        evidence_due_at="2026-12-20T10:00:00Z",
    )
    dispbook_bank = payment_for(
        conn,
        network,
        amount_cents=250,
        method="bank_transfer",
        status="completed",
        received_at="2026-12-09T13:00:00Z",
    )
    make(
        conn,
        "payment_dispute",
        payment_id=rid(dispbook_bank),
        customer_id=dispbook_customer,
        status="lost",
        amount_cents=250,
        reason="other",
        opened_at="2026-12-14T10:00:00Z",
        evidence_due_at="2026-12-21T10:00:00Z",
    )
    report = cross_money.dispute_status_payment_exposure(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "dispute_status",
        {
            "opened": {
                "disputes": 1,
                "amount_cents": 950,
                "payments": 1,
                "card_payments": 1,
                "fee_cents": 0,
                "amount_share_permille": 594,
            },
            "won": {"disputes": 1, "amount_cents": 400, "card_payments": 0},
            "lost": {"disputes": 1, "amount_cents": 250},
            "under_review": {"disputes": 0},
            "accepted": {"disputes": 0},
        },
        disputes=3,
        amount_cents=1600,
        fee_cents=0,
    )
