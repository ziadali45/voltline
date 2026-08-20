"""Cross-mix reports: demand joined across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    fault_on,
    generated_invoice,
    make,
    payment_for,
    reservation_on,
    session_on,
    type2_plug,
)
from voltline.domain import accounts, adjustments, cross_mix, invoicing, support_ops
from voltline.store import Record, rid


def test_session_tariff_currency_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    sesscur_euro = make(
        conn,
        "tariff",
        status="active",
        currency="EUR",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
    )
    session_on(conn, network, day=12, tariff_id=rid(sesscur_euro))
    report = cross_mix.session_tariff_currency_customers(conn, *DEC)
    expect_rows(
        report,
        "currencies",
        "currency",
        {
            "USD": {"sessions": 1, "amount_cents": 950, "customers": 1},
            "EUR": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
        },
        sessions=2,
    )


def test_reservation_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    resstd_plug = type2_plug(conn, network)
    resstd_driver = make(conn, "customer", email="zoe12@example.com")
    reservation_on(
        conn,
        network,
        day=12,
        hours=2,
        customer=resstd_driver,
        connector=resstd_plug,
        status="no_show",
        hold_fee=300,
    )
    report = cross_mix.reservation_connector_standard_customers(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {"connectors": 1, "reservations": 1, "completed": 1, "customers": 1},
            "type2": {"reservations": 1, "no_show": 1, "no_show_permille": 1000},
            "chademo": {"connectors": 0},
        },
        reservations=2,
    )


def test_fault_connector_standard_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault_on(
        conn,
        network,
        code="E-FS9",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    fltstd_plug = type2_plug(conn, network)
    fault_on(
        conn,
        network,
        connector_id=rid(fltstd_plug),
        code="E-T29",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-11T09:00:00Z",
    )
    connector_on(conn, network, label="CH1", standard="chademo", max_power_kw=50)
    report = cross_mix.fault_connector_standard_sites(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {"connectors": 1, "faults": 1, "severe": 1, "sites": 1},
            "type2": {"faults": 1, "severe": 0},
            "chademo": {"connectors": 1, "faults": 0},
        },
        faults=2,
    )


def test_invoice_status_due_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec8_invoice: Record,
) -> None:
    invdue_payer = make(conn, "customer", email="payer12@example.com")
    completed_session(conn, network, day=9, customer=invdue_payer)
    invdue_paid = generated_invoice(conn, network, invdue_payer, tax_bps=2000)
    invoicing.issue_invoice(conn, rid(invdue_paid), actor=ACTOR)
    invoicing.record_payment(
        conn,
        actor=ACTOR,
        customer_id=rid(invdue_payer),
        amount_cents=1140,
        method="card",
        invoice_id=rid(invdue_paid),
        received_at=at(12, 12),
    )
    invdue_drafter = make(conn, "customer", email="draft12@example.com")
    completed_session(conn, network, day=10, customer=invdue_drafter)
    generated_invoice(conn, network, invdue_drafter)
    report = cross_mix.invoice_status_due_customers(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "invoice_status",
        {
            "issued": {"invoices": 1, "total_cents": 950, "tax_cents": 0},
            "paid": {
                "invoices": 1,
                "total_cents": 1140,
                "tax_cents": 190,
                "collection_permille": 1000,
            },
            "draft": {"invoices": 1, "outstanding_cents": 950},
        },
        invoices=3,
    )


def test_payment_customer_credit_band_status(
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
    paycred_zero = make(conn, "customer", credit_limit_cents=0, email="zero12@example.com")
    make(
        conn,
        "payment",
        customer_id=rid(paycred_zero),
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-12T10:00:00Z",
    )
    make(conn, "customer", credit_limit_cents=10_000, email="mid12@example.com")
    report = cross_mix.payment_customer_credit_band_status(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "payments": 1, "completed": 1},
            "zero": {"customers": 1, "payments": 1, "failed": 1, "failure_permille": 1000},
            "50_to_199": {"customers": 1, "payments": 0},
        },
        payments=2,
    )


def test_dispute_reason_payment_method_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    drpay_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-11T09:00:00Z",
    )
    make(
        conn,
        "payment_dispute",
        payment_id=rid(drpay_card),
        customer_id=rid(network["customer"]),
        status="won",
    )
    drpay_driver = make(conn, "customer", email="dup12@example.com")
    drpay_wallet = make(
        conn,
        "payment",
        customer_id=rid(drpay_driver),
        amount_cents=200,
        method="wallet",
        status="completed",
        received_at="2026-12-11T10:00:00Z",
    )
    make(
        conn,
        "payment_dispute",
        payment_id=rid(drpay_wallet),
        customer_id=rid(drpay_driver),
        reason="duplicate",
        amount_cents=200,
        status="lost",
    )
    report = cross_mix.dispute_reason_payment_method_outcomes(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "dispute_reason",
        {
            "fraudulent": {
                "disputes": 1,
                "won": 1,
                "won_permille": 1000,
                "payment_methods": 1,
                "payment_amount_cents": 950,
                "completed_payments": 1,
            },
            "duplicate": {"disputes": 1, "lost": 1, "lost_permille": 1000, "amount_cents": 200},
            "other": {"disputes": 0},
        },
        disputes=2,
        amount_cents=1150,
    )


def test_credit_note_reason_invoice_status_mix(
    conn: sqlite3.Connection, network: dict[str, Record], dec8_invoice: Record
) -> None:
    make(
        conn,
        "credit_note",
        invoice_id=rid(dec8_invoice),
        customer_id=rid(network["customer"]),
        amount_cents=300,
        status="applied",
    )
    cnmix_driver = make(conn, "customer", email="credit12@example.com")
    completed_session(conn, network, day=9, customer=cnmix_driver)
    cnmix_invoice = generated_invoice(conn, network, cnmix_driver)
    make(
        conn,
        "credit_note",
        invoice_id=rid(cnmix_invoice),
        customer_id=rid(cnmix_driver),
        amount_cents=100,
        reason="billing_error",
    )
    report = cross_mix.credit_note_reason_invoice_status_mix(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "credit_reason",
        {
            "goodwill": {
                "notes": 1,
                "applied": 1,
                "applied_permille": 1000,
                "amount_cents": 300,
                "noted_outstanding_cents": 950,
            },
            "billing_error": {"notes": 1, "draft": 1, "invoices": 1, "paid_invoice_notes": 0},
            "outage": {"notes": 0},
        },
        notes=2,
        amount_cents=400,
    )


def test_dunning_stage_invoice_status_book(
    conn: sqlite3.Connection, network: dict[str, Record], dec8_invoice: Record
) -> None:
    adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(dec8_invoice), opened_on=date(2026, 12, 15)
    )
    dsbook_driver = make(conn, "customer", email="chase12@example.com")
    completed_session(conn, network, day=9, customer=dsbook_driver)
    dsbook_invoice = generated_invoice(conn, network, dsbook_driver)
    invoicing.issue_invoice(conn, rid(dsbook_invoice), actor=ACTOR)
    accounts.set_customer_status(conn, rid(dsbook_driver), "suspended", actor=ACTOR)
    dsbook_case = adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(dsbook_invoice), opened_on=date(2026, 12, 16)
    )
    for _stage in range(2):
        adjustments.escalate_dunning_case(conn, rid(dsbook_case), actor=ACTOR)
    report = cross_mix.dunning_stage_invoice_status_book(conn, *DEC)
    expect_rows(
        report,
        "stages",
        "dunning_stage",
        {
            "reminder": {
                "cases": 1,
                "open_cases": 1,
                "invoice_total_cents": 950,
                "invoice_recovery_permille": 0,
            },
            "final_notice": {
                "cases": 1,
                "escalated": 1,
                "escalated_permille": 1000,
                "suspended_customers": 1,
                "amount_cents": 950,
            },
            "legal": {"cases": 0},
        },
        cases=2,
        amount_cents=1900,
    )


def test_refund_method_payment_status_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    rmpay_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-11T09:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(rmpay_card),
        customer_id=rid(network["customer"]),
        amount_cents=950,
        status="processed",
    )
    rmpay_driver = make(conn, "customer", email="refund12@example.com")
    rmpay_wallet = make(
        conn,
        "payment",
        customer_id=rid(rmpay_driver),
        amount_cents=200,
        method="wallet",
        status="completed",
        received_at="2026-12-11T10:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(rmpay_wallet),
        customer_id=rid(rmpay_driver),
        amount_cents=200,
        method="wallet",
        status="failed",
    )
    report = cross_mix.refund_method_payment_status_outcomes(conn, *DEC)
    expect_rows(
        report,
        "methods",
        "refund_method",
        {
            "original": {
                "refunds": 1,
                "processed": 1,
                "processed_permille": 1000,
                "completed_payments": 1,
                "payment_amount_cents": 950,
            },
            "wallet": {"refunds": 1, "failed": 1, "failed_permille": 1000, "amount_cents": 200},
            "card": {"refunds": 0},
        },
        refunds=2,
        amount_cents=1150,
    )


def test_ticket_category_site_status_load(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="cannot_charge",
        subject="Connector will not start",
        priority="critical",
        opened_at=datetime(2026, 12, 10, 9, tzinfo=UTC),
        customer_id=rid(network["customer"]),
        site_id=rid(network["site"]),
        charge_point_id=rid(network["charge_point"]),
    )
    tcload_site = make(conn, "site", status="maintenance")
    tcload_driver = make(conn, "customer", email="ticket12@example.com")
    tcload_ticket = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="payment",
        subject="Card declined twice",
        priority="high",
        opened_at=datetime(2026, 12, 11, 9, tzinfo=UTC),
        customer_id=rid(tcload_driver),
        site_id=rid(tcload_site),
    )
    support_ops.assign_ticket(conn, rid(tcload_ticket), actor=ACTOR, assignee="sam")
    support_ops.transition_ticket(conn, rid(tcload_ticket), actor=ACTOR, target="triaged")
    support_ops.resolve_ticket(
        conn,
        rid(tcload_ticket),
        actor=ACTOR,
        resolution="Card re-authorised",
        at=datetime(2026, 12, 11, 12, tzinfo=UTC),
    )
    report = cross_mix.ticket_category_site_status_load(conn, *DEC)
    expect_rows(
        report,
        "categories",
        "ticket_category",
        {
            "cannot_charge": {
                "tickets": 1,
                "critical": 1,
                "critical_permille": 1000,
                "active_site_tickets": 1,
                "unresolved": 1,
                "unassigned": 1,
                "sites": 1,
            },
            "payment": {
                "tickets": 1,
                "resolved": 1,
                "resolved_permille": 1000,
                "maintenance_site_tickets": 1,
                "unassigned": 0,
            },
            "account": {"tickets": 0},
        },
        tickets=2,
        critical=1,
        unresolved=1,
    )


def test_evidence_kind_dispute_reason_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ekpay_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-11T09:00:00Z",
    )
    ekdis_won = make(
        conn,
        "payment_dispute",
        payment_id=rid(ekpay_card),
        customer_id=rid(network["customer"]),
        status="won",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(ekdis_won),
        kind="session_log",
        reference="log-12",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(ekdis_won),
        kind="receipt",
        reference="receipt-12",
    )
    ekpay_driver = make(conn, "customer", email="evidence12@example.com")
    ekpay_wallet = make(
        conn,
        "payment",
        customer_id=rid(ekpay_driver),
        amount_cents=200,
        method="wallet",
        status="completed",
        received_at="2026-12-11T10:00:00Z",
    )
    ekdis_lost = make(
        conn,
        "payment_dispute",
        payment_id=rid(ekpay_wallet),
        customer_id=rid(ekpay_driver),
        reason="duplicate",
        amount_cents=200,
        status="lost",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(ekdis_lost),
        kind="session_log",
        reference="log-13",
    )
    report = cross_mix.evidence_kind_dispute_reason_outcomes(conn, *DEC)
    expect_rows(
        report,
        "kinds",
        "evidence_kind",
        {
            "session_log": {
                "evidence_items": 2,
                "disputes": 2,
                "won_disputes": 1,
                "lost_disputes": 1,
                "won_permille": 500,
                "dispute_reasons": 2,
                "disputed_cents_touched": 1150,
                "items_per_dispute_milli": 1000,
            },
            "receipt": {"evidence_items": 1, "won_permille": 1000, "reference_items": 1},
            "other": {"evidence_items": 0},
        },
        evidence_items=3,
        disputes=3,
    )
