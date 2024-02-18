"""Cross-risk reports: exceptions across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make, make_campaign
from voltline.domain import cross_risk, faults, invoicing, roaming
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_source_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    srcjob_fault = faults.open_fault(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), code="E-SRC", severity="high",
            source="telemetry", reported_at=datetime(2026, 12, 10, 9, tzinfo=UTC))
    srcjob_job = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(srcjob_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(srcjob_job), actor=ACTOR, actual_cost_cents=9_000,
            moment=datetime(2026, 12, 11, 14, tzinfo=UTC))
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-CUST",
            severity="low", status="open", source="customer",
            reported_at="2026-12-12T09:00:00Z")
    report = cross_risk.fault_source_maintenance(conn, *DEC)
    by_srcjob = {row["source"]: row for row in report["sources"]}
    assert by_srcjob['telemetry']["faults"] == 1
    assert by_srcjob['telemetry']["jobs"] == 1
    assert by_srcjob['telemetry']["completed_jobs"] == 1
    assert by_srcjob['telemetry']["actual_cents"] == 9000
    assert by_srcjob['telemetry']["actual_vs_estimate_permille"] == 1125
    assert by_srcjob['customer']["faults"] == 1
    assert by_srcjob['customer']["jobs"] == 0
    assert by_srcjob['operator']["faults"] == 0
    assert by_srcjob['inspection']["faults"] == 0
    assert report["faults"] == 2
    assert report["jobs"] == 1


def test_payment_reference_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payref_invoice = issued_invoice(conn, network, day=9)
    make(conn, "payment", customer_id=rid(network["customer"]), invoice_id=rid(payref_invoice),
            amount_cents=950, method="card", status="completed", reference="INV-2026-001",
            received_at="2026-12-12T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=200,
            method="wallet", status="failed", received_at="2026-12-13T12:00:00Z")
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=100,
            method="cash", status="refunded", reference="AB12",
            received_at="2026-12-14T12:00:00Z")
    report = cross_risk.payment_reference_band_outcomes(conn, *DEC)
    by_payref = {row["reference_band"]: row for row in report["bands"]}
    assert by_payref['full_reference']["payments"] == 1
    assert by_payref['full_reference']["completed"] == 1
    assert by_payref['full_reference']["completed_cents"] == 950
    assert by_payref['no_reference']["payments"] == 1
    assert by_payref['no_reference']["failed"] == 1
    assert by_payref['short_reference']["payments"] == 1
    assert by_payref['short_reference']["refunded"] == 1
    assert report["payments"] == 3
    assert report["amount_cents"] == 1250
    assert "INV-2026-001" not in str(report)


def test_invoice_tax_band_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    taxpay_plain = issued_invoice(conn, network, day=8)
    make(conn, "payment", customer_id=rid(network["customer"]), invoice_id=rid(taxpay_plain),
            amount_cents=950, method="card", status="completed",
            received_at="2026-12-12T10:00:00Z")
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
    by_taxpay = {row["tax_band"]: row for row in report["bands"]}
    assert by_taxpay['no_tax']["invoices"] == 1
    assert by_taxpay['no_tax']["payments"] == 1
    assert by_taxpay['no_tax']["payment_cents"] == 950
    assert by_taxpay['10_to_24pct']["invoices"] == 1
    assert by_taxpay['10_to_24pct']["payments"] == 1
    assert by_taxpay['10_to_24pct']["payment_cents"] == 1140
    assert by_taxpay['under_10pct']["invoices"] == 0
    assert report["invoices"] == 2
    assert report["payments"] == 2
    assert report["payment_cents"] == 2090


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
    by_comband = {row["commission_band"]: row for row in report["bands"]}
    assert by_comband['10_to_19pct']["partners"] == 1
    assert by_comband['10_to_19pct']["settlements"] == 1
    assert by_comband['10_to_19pct']["gross_cents"] == 950
    assert by_comband['10_to_19pct']["commission_cents"] == 95
    assert by_comband['10_to_19pct']["commission_permille"] == 100
    assert by_comband['under_5pct']["partners"] == 1
    assert by_comband['under_5pct']["settlements"] == 0
    assert by_comband['20_plus_pct']["partners"] == 1
    assert by_comband['5_to_9pct']["partners"] == 0
    assert report["partners"] == 3
    assert report["settlements"] == 1


def test_campaign_target_version_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtver_first = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(tgtver_first),
            charge_point_id=rid(network["charge_point"]), status="updated")
    tgtver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    make(conn, "campaign_target", campaign_id=rid(tgtver_first),
            charge_point_id=rid(tgtver_point), status="failed")
    tgtver_second = make(conn, "firmware_campaign", name="Spring rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(tgtver_second),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_risk.campaign_target_version_outcomes(conn, *DEC)
    by_tgtver = {row["target_version"]: row for row in report["versions"]}
    assert by_tgtver['2.0.0']["campaigns"] == 1
    assert by_tgtver['2.0.0']["targets"] == 2
    assert by_tgtver['2.0.0']["updated"] == 1
    assert by_tgtver['2.0.0']["failed"] == 1
    assert by_tgtver['2.0.0']["failure_permille"] == 500
    assert by_tgtver['2.1.0']["campaigns"] == 1
    assert by_tgtver['2.1.0']["targets"] == 1
    assert by_tgtver['2.1.0']["pending"] == 1
    assert report["campaigns"] == 2
    assert report["targets"] == 3


def test_load_event_reason_site_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-10T17:00:00Z",
            ends_at="2026-12-10T19:00:00Z", cap_kw=200, reason="peak_shaving",
            status="completed")
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-11T17:00:00Z",
            ends_at="2026-12-11T18:00:00Z", cap_kw=150, reason="emergency", status="active")
    loadrs_site = make(conn, "site", status="maintenance", grid_capacity_kw=300)
    make(conn, "load_event", site_id=rid(loadrs_site), starts_at="2026-12-12T17:00:00Z",
            ends_at="2026-12-12T19:00:00Z", cap_kw=100, reason="grid_signal",
            status="scheduled")
    report = cross_risk.load_event_reason_site_status(conn, *DEC)
    by_loadrs = {row["reason"]: row for row in report["reasons"]}
    assert by_loadrs['peak_shaving']["events"] == 1
    assert by_loadrs['peak_shaving']["cap_kw_total"] == 200
    assert by_loadrs['peak_shaving']["active_site_events"] == 1
    assert by_loadrs['emergency']["events"] == 1
    assert by_loadrs['emergency']["cap_kw_total"] == 150
    assert by_loadrs['emergency']["active_events"] == 1
    assert by_loadrs['grid_signal']["events"] == 1
    assert by_loadrs['grid_signal']["maintenance_site_events"] == 1
    assert by_loadrs['maintenance']["events"] == 0
    assert report["events"] == 3
    assert report["cap_kw_total"] == 450
