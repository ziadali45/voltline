"""Cross-risk reports: exceptions across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    fault_on,
    generated_invoice,
    issued_invoice,
    load_event_on,
    make,
    make_campaign,
    opened_fault,
    payment_for,
    scheduled_job,
    settlement_for,
    target_on,
)
from voltline.domain import adjustments, cross_risk, debt_ops, faults, invoicing
from voltline.store import Record, rid


def test_fault_source_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    srcjob_fault = opened_fault(
        conn, network, "E-SRC", "high", source="telemetry", reported_at=at(10, 9)
    )
    srcjob_job = scheduled_job(
        conn, network, "Replace fan", estimated=8_000, technician="Ada", fault=srcjob_fault
    )
    faults.complete_maintenance(
        conn, rid(srcjob_job), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    fault_on(
        conn,
        network,
        code="E-CUST",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-12T09:00:00Z",
    )
    report = cross_risk.fault_source_maintenance(conn, *DEC)
    expect_rows(
        report,
        "sources",
        "source",
        {
            "telemetry": {
                "faults": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "actual_cents": 9000,
                "actual_vs_estimate_permille": 1125,
            },
            "customer": {"faults": 1, "jobs": 0},
            "operator": {"faults": 0},
            "inspection": {"faults": 0},
        },
        faults=2,
        jobs=1,
    )


def test_payment_reference_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payref_invoice = issued_invoice(conn, network, day=9)
    payment_for(
        conn,
        network,
        invoice_id=rid(payref_invoice),
        amount_cents=950,
        method="card",
        status="completed",
        reference="INV-2026-001",
        received_at="2026-12-12T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=200,
        method="wallet",
        status="failed",
        received_at="2026-12-13T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=100,
        method="cash",
        status="refunded",
        reference="AB12",
        received_at="2026-12-14T12:00:00Z",
    )
    report = cross_risk.payment_reference_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "reference_band",
        {
            "full_reference": {"payments": 1, "completed": 1, "completed_cents": 950},
            "no_reference": {"payments": 1, "failed": 1},
            "short_reference": {"payments": 1, "refunded": 1},
        },
        payments=3,
        amount_cents=1250,
        hidden=("INV-2026-001",),
    )


def test_invoice_tax_band_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    taxpay_plain = issued_invoice(conn, network, day=8)
    payment_for(
        conn,
        network,
        invoice_id=rid(taxpay_plain),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T10:00:00Z",
    )
    taxpay_customer = make(conn, "customer")
    completed_session(conn, network, day=9, customer=taxpay_customer)
    taxpay_taxed = generated_invoice(conn, network, taxpay_customer, tax_bps=2000)
    invoicing.issue_invoice(conn, rid(taxpay_taxed), actor=ACTOR)
    make(
        conn,
        "payment",
        customer_id=rid(taxpay_customer),
        invoice_id=rid(taxpay_taxed),
        amount_cents=1140,
        method="bank_transfer",
        status="completed",
        received_at="2026-12-13T10:00:00Z",
    )
    report = cross_risk.invoice_tax_band_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "tax_band",
        {
            "no_tax": {"invoices": 1, "payments": 1, "payment_cents": 950},
            "10_to_24pct": {"invoices": 1, "payments": 1, "payment_cents": 1140},
            "under_10pct": {"invoices": 0},
        },
        invoices=2,
        payments=2,
        payment_cents=2090,
    )


def test_settlement_commission_band_partners(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    comband_partner = make(
        conn, "roaming_partner", status="active", commission_bps=1000, settlement_currency="EUR"
    )
    completed_session(conn, network, day=9, partner=comband_partner)
    settlement_for(conn, comband_partner)
    make(conn, "roaming_partner", status="active", commission_bps=300, settlement_currency="USD")
    make(
        conn, "roaming_partner", status="suspended", commission_bps=2500, settlement_currency="GBP"
    )
    report = cross_risk.settlement_commission_band_partners(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "commission_band",
        {
            "10_to_19pct": {
                "partners": 1,
                "settlements": 1,
                "gross_cents": 950,
                "commission_cents": 95,
                "commission_permille": 100,
            },
            "under_5pct": {"partners": 1, "settlements": 0},
            "20_plus_pct": {"partners": 1},
            "5_to_9pct": {"partners": 0},
        },
        partners=3,
        settlements=1,
    )


def test_campaign_target_version_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtver_first = make_campaign(conn, "Winter rollout")
    target_on(conn, tgtver_first, network["charge_point"], status="updated")
    tgtver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, tgtver_first, tgtver_point, status="failed")
    tgtver_second = make(
        conn,
        "firmware_campaign",
        name="Spring rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    target_on(conn, tgtver_second, network["charge_point"], status="pending")
    report = cross_risk.campaign_target_version_outcomes(conn, *DEC)
    expect_rows(
        report,
        "versions",
        "target_version",
        {
            "2.0.0": {
                "campaigns": 1,
                "targets": 2,
                "updated": 1,
                "failed": 1,
                "failure_permille": 500,
            },
            "2.1.0": {"campaigns": 1, "targets": 1, "pending": 1},
        },
        campaigns=2,
        targets=3,
    )


def test_load_event_reason_site_status(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=150,
        reason="emergency",
        status="active",
    )
    loadrs_site = make(conn, "site", status="maintenance", grid_capacity_kw=300)
    make(
        conn,
        "load_event",
        site_id=rid(loadrs_site),
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T19:00:00Z",
        cap_kw=100,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_risk.load_event_reason_site_status(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "peak_shaving": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
            "emergency": {"events": 1, "cap_kw_total": 150, "active_events": 1},
            "grid_signal": {"events": 1, "maintenance_site_events": 1},
            "maintenance": {"events": 0},
        },
        events=3,
        cap_kw_total=450,
    )


def test_dispute_evidence_window_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    winpay_card = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-09T09:00:00Z",
    )
    winpay_rushed = make(
        conn,
        "payment_dispute",
        payment_id=rid(winpay_card),
        customer_id=rid(network["customer"]),
        status="lost",
        amount_cents=950,
        opened_at="2026-12-10T10:00:00Z",
        evidence_due_at="2026-12-12T10:00:00Z",
        processor_reference="PROC-SECRET-9",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(winpay_rushed),
        kind="receipt",
        reference="win-receipt-1",
        submitted_at="2026-12-11T10:00:00Z",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(winpay_rushed),
        kind="session_log",
        reference="win-log-1",
        submitted_at="2026-12-13T10:00:00Z",
    )
    winpay_driver = make(conn, "customer", email="window9@example.com")
    winpay_wallet = make(
        conn,
        "payment",
        customer_id=rid(winpay_driver),
        amount_cents=200,
        method="wallet",
        status="completed",
        received_at="2026-12-09T10:00:00Z",
    )
    make(
        conn,
        "payment_dispute",
        payment_id=rid(winpay_wallet),
        customer_id=rid(winpay_driver),
        reason="duplicate",
        status="won",
        amount_cents=200,
        opened_at="2026-12-10T11:00:00Z",
        evidence_due_at="2026-12-20T11:00:00Z",
    )
    winpay_cash = payment_for(
        conn,
        network,
        amount_cents=100,
        method="cash",
        status="completed",
        received_at="2026-12-09T11:00:00Z",
    )
    winpay_pending = make(
        conn,
        "payment_dispute",
        payment_id=rid(winpay_cash),
        customer_id=rid(network["customer"]),
        reason="other",
        status="under_review",
        amount_cents=100,
        opened_at="2026-12-11T10:00:00Z",
        evidence_due_at="2026-12-15T10:00:00Z",
    )
    make(
        conn,
        "dispute_evidence",
        payment_dispute_id=rid(winpay_pending),
        kind="other",
        reference="win-note-1",
        submitted_at="2026-12-12T10:00:00Z",
    )
    report = cross_risk.dispute_evidence_window_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "window_band",
        {
            "under_3d": {
                "disputes": 1,
                "lost": 1,
                "amount_cents": 950,
                "evidence_items": 2,
                "late_evidence": 1,
                "late_evidence_permille": 500,
                "evidence_per_dispute_milli": 2000,
                "disputes_without_evidence": 0,
            },
            "7_to_13d": {
                "disputes": 1,
                "won": 1,
                "won_permille": 1000,
                "evidence_items": 0,
                "disputes_without_evidence": 1,
            },
            "3_to_6d": {"disputes": 1, "undecided": 1, "evidence_items": 1},
            "14_plus_d": {"disputes": 0},
        },
        disputes=3,
        amount_cents=1250,
        evidence_items=3,
        hidden=("PROC-SECRET-9", "win-receipt-1"),
    )


def test_refund_payment_share_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sharepay_first = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-10T09:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(sharepay_first),
        customer_id=rid(network["customer"]),
        amount_cents=200,
        method="original",
        status="processed",
        requested_at="2026-12-12T09:00:00Z",
    )
    sharepay_second = payment_for(
        conn,
        network,
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-10T10:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(sharepay_second),
        customer_id=rid(network["customer"]),
        amount_cents=600,
        method="card",
        status="failed",
        requested_at="2026-12-12T10:00:00Z",
    )
    sharepay_third = payment_for(
        conn,
        network,
        amount_cents=400,
        method="wallet",
        status="refunded",
        received_at="2026-12-10T11:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(sharepay_third),
        customer_id=rid(network["customer"]),
        amount_cents=400,
        method="wallet",
        status="processed",
        requested_at="2026-12-13T09:00:00Z",
    )
    sharepay_fourth = payment_for(
        conn,
        network,
        amount_cents=300,
        method="cash",
        status="completed",
        received_at="2026-12-10T12:00:00Z",
    )
    make(
        conn,
        "refund",
        payment_id=rid(sharepay_fourth),
        customer_id=rid(network["customer"]),
        amount_cents=450,
        method="bank_transfer",
        status="requested",
        requested_at="2026-12-13T10:00:00Z",
    )
    report = cross_risk.refund_payment_share_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "share_band",
        {
            "under_half": {
                "refunds": 1,
                "processed": 1,
                "amount_cents": 200,
                "payment_amount_cents": 950,
                "refund_share_permille": 211,
                "processed_cents": 200,
            },
            "half_to_under_full": {
                "refunds": 1,
                "failed": 1,
                "amount_cents": 600,
                "refund_share_permille": 632,
                "processed_permille": 0,
            },
            "full_payment": {
                "refunds": 1,
                "processed": 1,
                "refund_share_permille": 1000,
                "completed_payments": 0,
            },
            "over_payment": {
                "refunds": 1,
                "amount_cents": 450,
                "payment_amount_cents": 300,
                "refund_share_permille": 1500,
            },
        },
        refunds=4,
        amount_cents=1650,
        processed_cents=600,
    )


def test_credit_note_invoice_share_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    credshare_invoice = issued_invoice(conn, network, day=8)
    credshare_customer = rid(network["customer"])
    make(
        conn,
        "credit_note",
        invoice_id=rid(credshare_invoice),
        customer_id=credshare_customer,
        status="applied",
        amount_cents=100,
        reason="billing_error",
        issued_on="2026-12-10",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credshare_invoice),
        customer_id=credshare_customer,
        status="issued",
        amount_cents=600,
        reason="goodwill",
        issued_on="2026-12-11",
    )
    make(
        conn,
        "credit_note",
        invoice_id=rid(credshare_invoice),
        customer_id=credshare_customer,
        status="void",
        amount_cents=950,
        reason="tax_correction",
        issued_on="2026-12-12",
    )
    report = cross_risk.credit_note_invoice_share_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "share_band",
        {
            "under_quarter": {
                "notes": 1,
                "applied": 1,
                "amount_cents": 100,
                "applied_cents": 100,
                "noted_invoice_total_cents": 950,
                "noted_outstanding_cents": 950,
                "credit_share_permille": 105,
            },
            "half_to_under_full": {
                "notes": 1,
                "issued": 1,
                "amount_cents": 600,
                "credit_share_permille": 632,
                "applied_permille": 0,
            },
            "full_or_more": {
                "notes": 1,
                "void": 1,
                "amount_cents": 950,
                "credit_share_permille": 1000,
            },
            "quarter_to_under_half": {"notes": 0},
            "no_invoice_total": {"notes": 0},
        },
        notes=3,
        amount_cents=1650,
        applied_cents=100,
    )


def test_dunning_promise_lead_band_collection(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    promise_invoice = issued_invoice(conn, network, day=8)
    adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(promise_invoice), opened_on=date(2026, 12, 15)
    )
    promise_quick = make(conn, "customer", email="promise9@example.com")
    completed_session(conn, network, day=9, customer=promise_quick)
    promise_quick_invoice = generated_invoice(conn, network, promise_quick)
    invoicing.issue_invoice(conn, rid(promise_quick_invoice), actor=ACTOR)
    promise_quick_case = adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(promise_quick_invoice), opened_on=date(2026, 12, 10)
    )
    adjustments.promise_dunning_payment(
        conn, rid(promise_quick_case), actor=ACTOR, promised_on=date(2026, 12, 14)
    )
    promise_slow = make(conn, "customer", email="promise10@example.com")
    completed_session(conn, network, day=10, customer=promise_slow)
    promise_slow_invoice = generated_invoice(conn, network, promise_slow)
    invoicing.issue_invoice(conn, rid(promise_slow_invoice), actor=ACTOR)
    promise_slow_case = adjustments.open_dunning_case(
        conn, actor=ACTOR, invoice_id=rid(promise_slow_invoice), opened_on=date(2026, 12, 5)
    )
    adjustments.promise_dunning_payment(
        conn, rid(promise_slow_case), actor=ACTOR, promised_on=date(2027, 1, 20)
    )
    report = cross_risk.dunning_promise_lead_band_collection(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "promise_band",
        {
            "no_promise": {
                "cases": 1,
                "promised": 0,
                "amount_cents": 950,
                "invoice_total_cents": 950,
                "invoice_recovery_permille": 0,
            },
            "within_7d": {"cases": 1, "promised": 1, "amount_cents": 950, "stages": 1},
            "over_30d": {"cases": 1, "promised": 1, "amount_cents": 950, "late_stage_cases": 0},
            "8_to_30d": {"cases": 0},
        },
        cases=3,
        amount_cents=2850,
        invoice_total_cents=2850,
    )


def test_access_attempt_reason_credential_risk(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    attempt_card = make(
        conn,
        "access_credential",
        customer_id=rid(network["customer"]),
        identifier="RFID-SECRET-1",
        kind="rfid",
        status="active",
    )
    make(
        conn,
        "access_attempt",
        access_credential_id=rid(attempt_card),
        charge_point_id=rid(network["charge_point"]),
        outcome="granted",
        reason="ok",
        attempted_at="2026-12-10T09:00:00Z",
    )
    make(
        conn,
        "access_attempt",
        access_credential_id=rid(attempt_card),
        charge_point_id=rid(network["charge_point"]),
        outcome="denied",
        reason="no_grant",
        attempted_at="2026-12-11T09:00:00Z",
    )
    make(
        conn,
        "access_attempt",
        access_credential_id=rid(attempt_card),
        charge_point_id=rid(network["charge_point"]),
        outcome="denied",
        reason="no_grant",
        attempted_at="2026-12-12T09:00:00Z",
    )
    attempt_driver = make(conn, "customer", email="attempt9@example.com")
    attempt_app = make(
        conn,
        "access_credential",
        customer_id=rid(attempt_driver),
        identifier="APP-SECRET-2",
        kind="app",
        status="blocked",
    )
    make(
        conn,
        "access_attempt",
        access_credential_id=rid(attempt_app),
        charge_point_id=rid(network["charge_point"]),
        outcome="denied",
        reason="blocked",
        attempted_at="2026-12-12T10:00:00Z",
    )
    report = cross_risk.access_attempt_reason_credential_risk(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "attempt_reason",
        {
            "ok": {
                "attempts": 1,
                "granted": 1,
                "denied": 0,
                "active_credentials": 1,
                "sites": 1,
                "denied_permille": 0,
            },
            "no_grant": {
                "attempts": 2,
                "denied": 2,
                "credentials": 1,
                "customers": 1,
                "attempts_per_credential_milli": 2000,
                "denied_permille": 1000,
            },
            "blocked": {
                "attempts": 1,
                "denied": 1,
                "blocked_credentials": 1,
                "credential_kinds": 1,
            },
            "expired": {"attempts": 0},
            "site_closed": {"attempts": 0},
        },
        attempts=4,
        granted=1,
        denied=3,
        hidden=("RFID-SECRET-1", "APP-SECRET-2"),
    )


def test_collection_contact_outcome_debt_book(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contact_case = make(
        conn,
        "debt_case",
        customer_id=rid(network["customer"]),
        status="open",
        balance_cents=4200,
        opened_on="2026-12-02",
    )
    debt_ops.record_payment(
        conn, rid(contact_case), actor=ACTOR, amount_cents=1050, paid_on=date(2026, 12, 16)
    )
    make(
        conn,
        "collection_contact",
        debt_case_id=rid(contact_case),
        channel="email",
        outcome="no_answer",
        contacted_on="2026-12-12",
    )
    make(
        conn,
        "collection_contact",
        debt_case_id=rid(contact_case),
        channel="phone",
        outcome="promised",
        contacted_on="2026-12-13",
    )
    make(
        conn,
        "collection_contact",
        debt_case_id=rid(contact_case),
        channel="email",
        outcome="promised",
        contacted_on="2026-12-14",
    )
    contact_driver = make(conn, "customer", email="contact9@example.com")
    contact_legal = make(
        conn,
        "debt_case",
        customer_id=rid(contact_driver),
        status="legal",
        balance_cents=2600,
        opened_on="2026-12-03",
    )
    make(
        conn,
        "collection_contact",
        debt_case_id=rid(contact_legal),
        channel="letter",
        outcome="disputed",
        contacted_on="2026-12-14",
    )
    make(
        conn,
        "collection_contact",
        debt_case_id=rid(contact_legal),
        channel="sms",
        outcome="vulnerable",
        contacted_on="2026-12-15",
    )
    report = cross_risk.collection_contact_outcome_debt_book(conn, *DEC)
    expect_rows(
        report,
        "outcomes",
        "contact_outcome",
        {
            "promised": {
                "contacts": 2,
                "cases": 1,
                "customers": 1,
                "touched_balance_cents": 4200,
                "touched_recovered_cents": 1050,
                "recovery_permille": 250,
                "contacts_per_case_milli": 2000,
                "unrecovered_cents": 3150,
                "open_cases": 1,
            },
            "no_answer": {
                "contacts": 1,
                "cases": 1,
                "touched_balance_cents": 4200,
                "recovery_permille": 250,
            },
            "disputed": {
                "contacts": 1,
                "cases": 1,
                "touched_balance_cents": 2600,
                "legal_cases": 1,
                "recovery_permille": 0,
                "unrecovered_cents": 2600,
            },
            "vulnerable": {"contacts": 1, "legal_cases": 1},
            "paid": {"contacts": 0},
            "wrong_party": {"contacts": 0},
        },
        contacts=5,
    )
