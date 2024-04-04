"""Cross-mix reports: demand joined across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    issued_invoice,
    make,
    seeded_booking,
    start_session,
)
from voltline.domain import charging, cross_mix, invoicing
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_tariff_currency_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    sesscur_euro = make(conn, "tariff", status="active", currency="EUR",
            energy_rate_cents_per_kwh=45, session_fee_cents=50)
    sesscur_session = start_session(conn, network, tariff_id=rid(sesscur_euro),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(sesscur_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_mix.session_tariff_currency_customers(conn, *DEC)
    by_sesscur = {row["currency"]: row for row in report["currencies"]}
    assert by_sesscur['USD']["sessions"] == 1
    assert by_sesscur['USD']["amount_cents"] == 950
    assert by_sesscur['USD']["customers"] == 1
    assert by_sesscur['EUR']["sessions"] == 1
    assert by_sesscur['EUR']["energy_mwh"] == 10000000
    assert by_sesscur['EUR']["amount_cents"] == 500
    assert report["sessions"] == 2


def test_reservation_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    resstd_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    resstd_driver = make(conn, "customer", email="zoe12@example.com")
    seeded_booking(conn, network, resstd_driver, datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 12, tzinfo=UTC), status="no_show", hold_fee=300,
            connector=resstd_plug)
    report = cross_mix.reservation_connector_standard_customers(conn, *DEC)
    by_resstd = {row["standard"]: row for row in report["standards"]}
    assert by_resstd['ccs']["connectors"] == 1
    assert by_resstd['ccs']["reservations"] == 1
    assert by_resstd['ccs']["completed"] == 1
    assert by_resstd['ccs']["customers"] == 1
    assert by_resstd['type2']["reservations"] == 1
    assert by_resstd['type2']["no_show"] == 1
    assert by_resstd['type2']["no_show_permille"] == 1000
    assert by_resstd['chademo']["connectors"] == 0
    assert report["reservations"] == 2


def test_fault_connector_standard_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(network["connector"]), code="E-FS9", severity="high",
            status="open", source="telemetry", reported_at="2026-12-10T09:00:00Z")
    fltstd_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(fltstd_plug), code="E-T29", severity="low", status="open",
            source="customer", reported_at="2026-12-11T09:00:00Z")
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="CH1",
            standard="chademo", max_power_kw=50)
    report = cross_mix.fault_connector_standard_sites(conn, *DEC)
    by_fltstd = {row["standard"]: row for row in report["standards"]}
    assert by_fltstd['ccs']["connectors"] == 1
    assert by_fltstd['ccs']["faults"] == 1
    assert by_fltstd['ccs']["severe"] == 1
    assert by_fltstd['ccs']["sites"] == 1
    assert by_fltstd['type2']["faults"] == 1
    assert by_fltstd['type2']["severe"] == 0
    assert by_fltstd['chademo']["connectors"] == 1
    assert by_fltstd['chademo']["faults"] == 0
    assert report["faults"] == 2


def test_invoice_status_due_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=8)
    invdue_payer = make(conn, "customer", email="payer12@example.com")
    completed_session(conn, network, day=9, customer=invdue_payer)
    invdue_paid = invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invdue_payer),
            period_start=DEC[0], period_end=DEC[1], tax_bps=2000)
    invoicing.issue_invoice(conn, rid(invdue_paid), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(invdue_payer),
            amount_cents=1140, method="card", invoice_id=rid(invdue_paid),
            received_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    invdue_drafter = make(conn, "customer", email="draft12@example.com")
    completed_session(conn, network, day=10, customer=invdue_drafter)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invdue_drafter),
            period_start=DEC[0], period_end=DEC[1])
    report = cross_mix.invoice_status_due_customers(conn, *DEC)
    by_invdue = {row["invoice_status"]: row for row in report["statuses"]}
    assert by_invdue['issued']["invoices"] == 1
    assert by_invdue['issued']["total_cents"] == 950
    assert by_invdue['issued']["tax_cents"] == 0
    assert by_invdue['paid']["invoices"] == 1
    assert by_invdue['paid']["total_cents"] == 1140
    assert by_invdue['paid']["tax_cents"] == 190
    assert by_invdue['paid']["collection_permille"] == 1000
    assert by_invdue['draft']["invoices"] == 1
    assert by_invdue['draft']["outstanding_cents"] == 950
    assert report["invoices"] == 3


def test_payment_customer_credit_band_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]), amount_cents=950,
            method="card", status="completed", received_at="2026-12-12T09:00:00Z")
    paycred_zero = make(conn, "customer", credit_limit_cents=0, email="zero12@example.com")
    make(conn, "payment", customer_id=rid(paycred_zero), amount_cents=200, method="wallet",
            status="failed", received_at="2026-12-12T10:00:00Z")
    make(conn, "customer", credit_limit_cents=10_000, email="mid12@example.com")
    report = cross_mix.payment_customer_credit_band_status(conn, *DEC)
    by_paycred = {row["credit_band"]: row for row in report["bands"]}
    assert by_paycred['200_plus']["customers"] == 1
    assert by_paycred['200_plus']["payments"] == 1
    assert by_paycred['200_plus']["completed"] == 1
    assert by_paycred['zero']["customers"] == 1
    assert by_paycred['zero']["payments"] == 1
    assert by_paycred['zero']["failed"] == 1
    assert by_paycred['zero']["failure_permille"] == 1000
    assert by_paycred['50_to_199']["customers"] == 1
    assert by_paycred['50_to_199']["payments"] == 0
    assert report["payments"] == 2
