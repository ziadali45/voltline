"""Cross-income reports: billing periods and partners. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    expect_rows,
    generated_invoice,
    make,
    payment_for,
    settlement_for,
)
from voltline.domain import adjustments, cross_income, invoicing
from voltline.store import Record, rid


def test_invoice_period_length_band_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    invlen_weekly = make(conn, "customer", email="weekly10@example.com")
    completed_session(conn, network, day=9, customer=invlen_weekly)
    invlen_week_invoice = generated_invoice(
        conn, network, invlen_weekly, period_start=date(2026, 12, 7), period_end=date(2026, 12, 13)
    )
    invoicing.issue_invoice(conn, rid(invlen_week_invoice), actor=ACTOR)
    report = cross_income.invoice_period_length_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "period_length_band",
        {
            "1_to_4w": {"invoices": 1, "total_cents": 950, "customers": 1},
            "under_1w": {"invoices": 1, "total_cents": 950},
            "1_to_3m": {"invoices": 0},
        },
        invoices=2,
    )


def test_payment_method_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T09:00:00Z",
    )
    paymeth_suspended = make(conn, "customer", status="suspended", email="held10@example.com")
    make(
        conn,
        "payment",
        customer_id=rid(paymeth_suspended),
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
    report = cross_income.payment_method_customer_status(conn, *DEC)
    expect_rows(
        report,
        "methods",
        "method",
        {
            "card": {"payments": 1, "completed": 1, "completed_cents": 950},
            "wallet": {"payments": 1, "failed": 1, "suspended_customers": 1},
            "cash": {"refunded": 1},
            "bank_transfer": {"pending": 1},
        },
        payments=4,
    )


def test_settlement_due_band_partners(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    setdue_partner = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=9, partner=setdue_partner, external_id="EXT-DUE-1")
    settlement_for(conn, setdue_partner)
    setdue_rival = make(
        conn, "roaming_partner", status="active", commission_bps=2500, settlement_currency="USD"
    )
    make(
        conn,
        "settlement",
        roaming_partner_id=rid(setdue_rival),
        period_start="2026-11-01",
        period_end="2026-11-30",
        status="disputed",
        due_on="2026-12-10",
    )
    setdue_third = make(
        conn, "roaming_partner", status="suspended", commission_bps=900, settlement_currency="GBP"
    )
    make(
        conn,
        "settlement",
        roaming_partner_id=rid(setdue_third),
        period_start="2026-11-01",
        period_end="2026-11-30",
        status="paid",
        due_on="2026-12-25",
    )
    report = cross_income.settlement_due_band_partners(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "due_band",
        {
            "later": {"settlements": 1, "gross_cents": 950, "net_cents": 855},
            "overdue_by_date": {"settlements": 1, "disputed": 1},
            "closed": {"settlements": 1},
            "due_within_14": {"settlements": 0},
        },
        settlements=3,
    )


def test_customer_balance_band_payments(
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
    balpay_owing = make(conn, "customer", email="owing10@example.com")
    completed_session(conn, network, day=11, customer=balpay_owing)
    make(
        conn,
        "payment",
        customer_id=rid(balpay_owing),
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-12T12:00:00Z",
    )
    make(conn, "customer", email="quiet10@example.com")
    report = cross_income.customer_balance_band_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "balance_band",
        {
            "settled": {"customers": 2, "payments": 1, "completed_cents": 950},
            "under_10": {"customers": 1, "payments": 1, "failed": 1, "failure_permille": 1000},
            "100_plus": {"customers": 0},
        },
        payments=2,
    )


def test_roaming_partner_status_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    partstat_active = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=10, partner=partstat_active, external_id="EXT-ACT-1")
    partstat_gone = make(
        conn, "roaming_partner", status="active", commission_bps=1500, settlement_currency="USD"
    )
    completed_session(
        conn, network, day=12, partner=partstat_gone, external_id="EXT-GONE-1", end_meter=11_000_000
    )
    # Sold while active, terminated afterwards.
    conn.execute(
        "UPDATE roaming_partners SET status = 'terminated' WHERE id = ?", (rid(partstat_gone),)
    )
    make(conn, "roaming_partner", status="suspended", commission_bps=900, settlement_currency="GBP")
    report = cross_income.roaming_partner_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "partner_status",
        {
            "active": {"partners": 1, "sessions": 1, "amount_cents": 950},
            "terminated": {"partners": 1, "sessions": 1, "energy_mwh": 10000000},
            "suspended": {"partners": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_invoice_customer_credit_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    credinv_zero = make(conn, "customer", credit_limit_cents=0, email="zeroinv@example.com")
    completed_session(conn, network, day=9, customer=credinv_zero)
    generated_invoice(conn, network, credinv_zero)
    make(conn, "customer", credit_limit_cents=10_000, email="midinv@example.com")
    report = cross_income.invoice_customer_credit_band(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "invoices": 1, "issued": 1, "total_cents": 950},
            "zero": {"customers": 1, "invoices": 1, "issued": 0},
            "50_to_199": {"customers": 1, "invoices": 0},
        },
        invoices=2,
    )


def test_customer_tax_presence_invoices(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    taxpres_business = make(conn, "customer", tax_id="TAX-77", email="business10@example.com")
    completed_session(conn, network, day=9, customer=taxpres_business)
    taxpres_invoice = generated_invoice(conn, network, taxpres_business)
    invoicing.issue_invoice(conn, rid(taxpres_invoice), actor=ACTOR)
    make(conn, "customer", tax_id="TAX-88", email="quietbiz10@example.com")
    report = cross_income.customer_tax_presence_invoices(conn, *DEC)
    expect_rows(
        report,
        "presences",
        "tax_presence",
        {
            "with_tax_id": {
                "customers": 2,
                "invoices": 1,
                "issued": 1,
                "total_cents": 950,
                "tax_cents": 0,
                "collection_permille": 0,
                "invoices_per_customer_milli": 500,
            },
            "without_tax_id": {
                "customers": 1,
                "invoices": 1,
                "issued": 1,
                "outstanding_cents": 950,
            },
        },
        hidden=("TAX-77", "TAX-88"),
        customers=3,
        invoices=2,
        total_cents=1900,
        outstanding_cents=1900,
    )


def test_partner_integration_presence_settlements(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    intpres_both = make(
        conn,
        "roaming_partner",
        status="active",
        commission_bps=1000,
        settlement_currency="EUR",
        contact_email="ops@both.example",
        api_base_url="https://both.example/api",
    )
    completed_session(conn, network, day=9, partner=intpres_both, external_id="EXT-INT-1")
    settlement_for(conn, intpres_both)
    intpres_api = make(
        conn,
        "roaming_partner",
        status="active",
        commission_bps=1500,
        settlement_currency="USD",
        api_base_url="https://api.example/v1",
    )
    make(
        conn,
        "settlement",
        roaming_partner_id=rid(intpres_api),
        period_start="2026-12-01",
        period_end="2026-12-31",
        status="disputed",
    )
    make(
        conn,
        "roaming_partner",
        status="suspended",
        commission_bps=900,
        settlement_currency="GBP",
        contact_email="ops@contact.example",
    )
    make(conn, "roaming_partner", status="active", commission_bps=500, settlement_currency="EUR")
    report = cross_income.partner_integration_presence_settlements(conn, *DEC)
    expect_rows(
        report,
        "presences",
        "integration_presence",
        {
            "api_and_contact": {
                "partners": 1,
                "settlements": 1,
                "gross_cents": 950,
                "commission_cents": 95,
                "net_cents": 855,
                "session_count": 1,
                "disputed": 0,
                "commission_permille": 100,
            },
            "api_only": {"partners": 1, "settlements": 1, "disputed": 1, "dispute_permille": 1000},
            "contact_only": {"partners": 1, "settlements": 0},
            "neither": {"partners": 1, "settlements": 0},
        },
        hidden=("ops@both.example", "https://api.example/v1"),
        partners=4,
        settlements=2,
        gross_cents=950,
        net_cents=855,
    )


def test_invoice_session_count_band_collection(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    sessband_pair = make(conn, "customer", email="pair10@example.com")
    completed_session(conn, network, day=9, customer=sessband_pair)
    completed_session(conn, network, day=10, customer=sessband_pair)
    generated_invoice(conn, network, sessband_pair)
    sessband_empty = make(conn, "customer", email="empty10@example.com")
    generated_invoice(conn, network, sessband_empty)
    report = cross_income.invoice_session_count_band_collection(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "session_count_band",
        {
            "one_session": {
                "invoices": 1,
                "sessions": 1,
                "energy_mwh": 20000000,
                "issued": 1,
                "total_cents": 950,
            },
            "two_to_five": {
                "invoices": 1,
                "sessions": 2,
                "total_cents": 1900,
                "sessions_per_invoice_milli": 2000,
            },
            "no_sessions": {"invoices": 1, "sessions": 0, "total_cents": 0},
            "six_plus": {"invoices": 0},
        },
        invoices=3,
        sessions=3,
        total_cents=2850,
        outstanding_cents=2850,
    )


def test_credit_note_reason_invoice_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
        amount_cents=300,
        status="applied",
        issued_on="2026-12-10",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
        amount_cents=200,
        status="issued",
        issued_on="2026-12-11",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(invoice),
        customer_id=rid(network["customer"]),
        reason="billing_error",
        amount_cents=100,
        status="void",
        issued_on="2026-12-12",
    )
    credreason_paid = make(conn, "customer", email="paidcred10@example.com")
    completed_session(conn, network, day=9, customer=credreason_paid)
    credreason_invoice = generated_invoice(conn, network, credreason_paid)
    invoicing.issue_invoice(conn, rid(credreason_invoice), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(credreason_paid),
        amount_cents=950,
        method="card",
        invoice_id=rid(credreason_invoice),
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credreason_invoice),
        customer_id=rid(credreason_paid),
        reason="tax_correction",
        amount_cents=50,
        status="issued",
        issued_on="2026-12-13",
    )
    report = cross_income.credit_note_reason_invoice_outcomes(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "goodwill": {
                "credit_notes": 2,
                "invoices": 1,
                "amount_cents": 500,
                "applied_cents": 300,
                "issued_notes": 1,
                "applied_notes": 1,
                "applied_share_permille": 600,
                "paid_invoices": 0,
            },
            "billing_error": {"credit_notes": 1, "void_notes": 1, "amount_cents": 100},
            "tax_correction": {"credit_notes": 1, "paid_invoices": 1, "amount_cents": 50},
            "outage": {"credit_notes": 0},
        },
        credit_notes=4,
        amount_cents=650,
        applied_cents=300,
    )


def test_refund_method_payment_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    refmeth_original = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="refunded",
        invoice_id=rid(invoice),
        received_at="2026-12-12T09:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(refmeth_original),
        customer_id=rid(network["customer"]),
        method="original",
        amount_cents=950,
        status="processed",
        requested_at="2026-12-13T09:00:00Z",
    )
    refmeth_wallet = payment_for(
        conn,
        network,
        amount_cents=200,
        method="wallet",
        status="completed",
        received_at="2026-12-12T10:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(refmeth_wallet),
        customer_id=rid(network["customer"]),
        method="card",
        amount_cents=200,
        status="rejected",
        requested_at="2026-12-13T10:00:00Z",
    )
    refmeth_cash = payment_for(
        conn,
        network,
        amount_cents=100,
        method="cash",
        status="completed",
        received_at="2026-12-12T11:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(refmeth_cash),
        customer_id=rid(network["customer"]),
        method="bank_transfer",
        amount_cents=100,
        status="failed",
        requested_at="2026-12-13T11:00:00Z",
    )
    report = cross_income.refund_method_payment_outcomes(conn, *DEC)
    expect_rows(
        report,
        "methods",
        "refund_method",
        {
            "original": {
                "refunds": 1,
                "payments": 1,
                "processed": 1,
                "processed_cents": 950,
                "processed_share_permille": 1000,
                "invoice_linked": 1,
                "refunded_payments": 1,
                "payment_methods": 1,
            },
            "card": {"refunds": 1, "rejected": 1, "amount_cents": 200, "processed": 0},
            "bank_transfer": {"refunds": 1, "failed": 1, "amount_cents": 100},
            "wallet": {"refunds": 0},
        },
        refunds=3,
        amount_cents=1250,
        processed_cents=950,
    )


def test_dunning_stage_invoice_collection(
    conn: sqlite3.Connection, network: dict[str, Record], invoice: Record
) -> None:
    dunstage_promised = adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(invoice), opened_on=date(2026, 12, 15)
    )
    adjustments.promise_dunning_payment(
        conn, rid(dunstage_promised), actor=ACTOR, promised_on=date(2026, 12, 20)
    )
    dunstage_held = make(conn, "customer", email="dunned10@example.com")
    completed_session(conn, network, day=9, customer=dunstage_held)
    dunstage_invoice = generated_invoice(conn, network, dunstage_held)
    invoicing.issue_invoice(conn, rid(dunstage_invoice), actor=ACTOR)
    # Charged while active, suspended before collection escalated.
    conn.execute("UPDATE customers SET status = 'suspended' WHERE id = ?", (rid(dunstage_held),))
    dunstage_case = adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(dunstage_invoice), opened_on=date(2026, 12, 16)
    )
    for _stage in range(3):
        adjustments.escalate_dunning_case(conn, rid(dunstage_case), actor=ACTOR)
    dunstage_fresh = make(conn, "customer", email="freshdun10@example.com")
    completed_session(conn, network, day=11, customer=dunstage_fresh)
    dunstage_fresh_invoice = generated_invoice(conn, network, dunstage_fresh)
    invoicing.issue_invoice(conn, rid(dunstage_fresh_invoice), actor=ACTOR)
    adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(dunstage_fresh_invoice), opened_on=date(2026, 12, 17)
    )
    report = cross_income.dunning_stage_invoice_collection(conn, *DEC)
    expect_rows(
        report,
        "stages",
        "stage",
        {
            "reminder": {
                "cases": 2,
                "invoices": 2,
                "customers": 2,
                "amount_cents": 1900,
                "open_cases": 1,
                "promised": 1,
                "outstanding_cents": 1900,
                "outstanding_share_permille": 1000,
                "suspended_customers": 0,
            },
            "collections": {
                "cases": 1,
                "suspended_customers": 1,
                "escalated": 1,
                "amount_cents": 950,
                "outstanding_cents": 950,
                "paid_cases": 0,
            },
            "legal": {"cases": 0},
        },
        cases=3,
        amount_cents=2850,
        outstanding_cents=2850,
    )
