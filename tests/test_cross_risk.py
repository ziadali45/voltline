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
    issued_invoice,
    load_event_on,
    make,
    make_campaign,
    payment_for,
    target_on,
)
from voltline.domain import cross_risk, faults, invoicing, roaming
from voltline.store import Record, rid


def test_fault_source_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    srcjob_fault = faults.open_fault(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), code="E-SRC", severity="high",
            source="telemetry", reported_at=at(10, 9))
    srcjob_job = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(srcjob_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(srcjob_job), actor=ACTOR, actual_cost_cents=9_000,
            moment=at(11, 14))
    fault_on(conn, network, code="E-CUST", severity="low", status="open", source="customer",
        reported_at="2026-12-12T09:00:00Z")
    report = cross_risk.fault_source_maintenance(conn, *DEC)
    expect_rows(report, "sources", "source", {
        "telemetry": { "faults": 1, "jobs": 1, "completed_jobs": 1, "actual_cents": 9000,
            "actual_vs_estimate_permille": 1125},
        "customer": {"faults": 1, "jobs": 0},
        "operator": {"faults": 0},
        "inspection": {"faults": 0},
    }, faults=2, jobs=1)


def test_payment_reference_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payref_invoice = issued_invoice(conn, network, day=9)
    payment_for(conn, network, invoice_id=rid(payref_invoice), amount_cents=950, method="card",
        status="completed", reference="INV-2026-001", received_at="2026-12-12T12:00:00Z")
    payment_for(conn, network, amount_cents=200, method="wallet", status="failed",
        received_at="2026-12-13T12:00:00Z")
    payment_for(conn, network, amount_cents=100, method="cash", status="refunded", reference="AB12",
        received_at="2026-12-14T12:00:00Z")
    report = cross_risk.payment_reference_band_outcomes(conn, *DEC)
    expect_rows(report, "bands", "reference_band", {
        "full_reference": {"payments": 1, "completed": 1, "completed_cents": 950},
        "no_reference": {"payments": 1, "failed": 1},
        "short_reference": {"payments": 1, "refunded": 1},
    }, payments=3, amount_cents=1250, hidden=("INV-2026-001",))


def test_invoice_tax_band_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    taxpay_plain = issued_invoice(conn, network, day=8)
    payment_for(conn, network, invoice_id=rid(taxpay_plain), amount_cents=950, method="card",
        status="completed", received_at="2026-12-12T10:00:00Z")
    taxpay_customer = make(conn, "customer")
    completed_session(conn, network, day=9, customer=taxpay_customer)
    taxpay_taxed = invoicing.generate_invoice(conn, actor=ACTOR,
            customer_id=rid(taxpay_customer), period_start=DEC[0], period_end=DEC[1],
            tax_bps=2000)
    invoicing.issue_invoice(conn, rid(taxpay_taxed), actor=ACTOR)
    make(conn, "payment", customer_id=rid(taxpay_customer), invoice_id=rid(taxpay_taxed),
            amount_cents=1140, method="bank_transfer", status="completed",
            received_at="2026-12-13T10:00:00Z")
    report = cross_risk.invoice_tax_band_payments(conn, *DEC)
    expect_rows(report, "bands", "tax_band", {
        "no_tax": {"invoices": 1, "payments": 1, "payment_cents": 950},
        "10_to_24pct": {"invoices": 1, "payments": 1, "payment_cents": 1140},
        "under_10pct": {"invoices": 0},
    }, invoices=2, payments=2, payment_cents=2090)


def test_settlement_commission_band_partners(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    comband_partner = make(conn, "roaming_partner", status="active", commission_bps=1000,
            settlement_currency="EUR")
    completed_session(conn, network, day=9, partner=comband_partner)
    roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(comband_partner),
            period_start=DEC[0], period_end=DEC[1])
    make(conn, "roaming_partner", status="active", commission_bps=300,
            settlement_currency="USD")
    make(conn, "roaming_partner", status="suspended", commission_bps=2500,
            settlement_currency="GBP")
    report = cross_risk.settlement_commission_band_partners(conn, *DEC)
    expect_rows(report, "bands", "commission_band", {
        "10_to_19pct": { "partners": 1, "settlements": 1, "gross_cents": 950,
            "commission_cents": 95, "commission_permille": 100},
        "under_5pct": {"partners": 1, "settlements": 0},
        "20_plus_pct": {"partners": 1},
        "5_to_9pct": {"partners": 0},
    }, partners=3, settlements=1)


def test_campaign_target_version_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtver_first = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(tgtver_first),
            charge_point_id=rid(network["charge_point"]), status="updated")
    tgtver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, tgtver_first, tgtver_point, status="failed")
    tgtver_second = make(conn, "firmware_campaign", name="Spring rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(tgtver_second),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_risk.campaign_target_version_outcomes(conn, *DEC)
    expect_rows(report, "versions", "target_version", {
        "2.0.0": { "campaigns": 1, "targets": 2, "updated": 1, "failed": 1,
            "failure_permille": 500},
        "2.1.0": {"campaigns": 1, "targets": 1, "pending": 1},
    }, campaigns=2, targets=3)


def test_load_event_reason_site_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    load_event_on(conn, network, starts_at="2026-12-10T17:00:00Z", ends_at="2026-12-10T19:00:00Z",
        cap_kw=200, reason="peak_shaving", status="completed")
    load_event_on(conn, network, starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T18:00:00Z",
        cap_kw=150, reason="emergency", status="active")
    loadrs_site = make(conn, "site", status="maintenance", grid_capacity_kw=300)
    make(conn, "load_event", site_id=rid(loadrs_site), starts_at="2026-12-12T17:00:00Z",
            ends_at="2026-12-12T19:00:00Z", cap_kw=100, reason="grid_signal",
            status="scheduled")
    report = cross_risk.load_event_reason_site_status(conn, *DEC)
    expect_rows(report, "reasons", "reason", {
        "peak_shaving": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
        "emergency": {"events": 1, "cap_kw_total": 150, "active_events": 1},
        "grid_signal": {"events": 1, "maintenance_site_events": 1},
        "maintenance": {"events": 0},
    }, events=3, cap_kw_total=450)
