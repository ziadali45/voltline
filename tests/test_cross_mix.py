"""Cross-mix reports: demand joined across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    fault_on,
    issued_invoice,
    make,
    payment_for,
    reservation_on,
    session_on,
    type2_plug,
)
from voltline.domain import cross_mix, invoicing
from voltline.store import Record, rid


def test_session_tariff_currency_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    sesscur_euro = make(conn, "tariff", status="active", currency="EUR",
            energy_rate_cents_per_kwh=45, session_fee_cents=50)
    session_on(conn, network, day=12, tariff_id=rid(sesscur_euro))
    report = cross_mix.session_tariff_currency_customers(conn, *DEC)
    expect_rows(report, "currencies", "currency", {
        "USD": {"sessions": 1, "amount_cents": 950, "customers": 1},
        "EUR": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
    }, sessions=2)


def test_reservation_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    reservation_on(conn, network, day=10, status="completed", hold_fee=500)
    resstd_plug = type2_plug(conn, network)
    resstd_driver = make(conn, "customer", email="zoe12@example.com")
    reservation_on(conn, network, day=12, hours=2, customer=resstd_driver,
        connector=resstd_plug, status="no_show", hold_fee=300)
    report = cross_mix.reservation_connector_standard_customers(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {"connectors": 1, "reservations": 1, "completed": 1, "customers": 1},
        "type2": {"reservations": 1, "no_show": 1, "no_show_permille": 1000},
        "chademo": {"connectors": 0},
    }, reservations=2)


def test_fault_connector_standard_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault_on(conn, network, code="E-FS9", severity="high", status="open", source="telemetry",
        reported_at="2026-12-10T09:00:00Z")
    fltstd_plug = type2_plug(conn, network)
    fault_on(conn, network, connector_id=rid(fltstd_plug), code="E-T29", severity="low",
        status="open", source="customer", reported_at="2026-12-11T09:00:00Z")
    connector_on(conn, network, label="CH1", standard="chademo", max_power_kw=50)
    report = cross_mix.fault_connector_standard_sites(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {"connectors": 1, "faults": 1, "severe": 1, "sites": 1},
        "type2": {"faults": 1, "severe": 0},
        "chademo": {"connectors": 1, "faults": 0},
    }, faults=2)


def test_invoice_status_due_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    issued_invoice(conn, network, day=8)
    invdue_payer = make(conn, "customer", email="payer12@example.com")
    completed_session(conn, network, day=9, customer=invdue_payer)
    invdue_paid = invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invdue_payer),
            period_start=DEC[0], period_end=DEC[1], tax_bps=2000)
    invoicing.issue_invoice(conn, rid(invdue_paid), actor=ACTOR)
    invoicing.record_payment(conn, actor=ACTOR, customer_id=rid(invdue_payer),
            amount_cents=1140, method="card", invoice_id=rid(invdue_paid),
            received_at=at(12, 12))
    invdue_drafter = make(conn, "customer", email="draft12@example.com")
    completed_session(conn, network, day=10, customer=invdue_drafter)
    invoicing.generate_invoice(conn, actor=ACTOR, customer_id=rid(invdue_drafter),
            period_start=DEC[0], period_end=DEC[1])
    report = cross_mix.invoice_status_due_customers(conn, *DEC)
    expect_rows(report, "statuses", "invoice_status", {
        "issued": {"invoices": 1, "total_cents": 950, "tax_cents": 0},
        "paid": {
            "invoices": 1,
            "total_cents": 1140,
            "tax_cents": 190,
            "collection_permille": 1000,
        },
        "draft": {"invoices": 1, "outstanding_cents": 950},
    }, invoices=3)


def test_payment_customer_credit_band_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payment_for(conn, network, amount_cents=950, method="card", status="completed",
        received_at="2026-12-12T09:00:00Z")
    paycred_zero = make(conn, "customer", credit_limit_cents=0, email="zero12@example.com")
    make(conn, "payment", customer_id=rid(paycred_zero), amount_cents=200, method="wallet",
            status="failed", received_at="2026-12-12T10:00:00Z")
    make(conn, "customer", credit_limit_cents=10_000, email="mid12@example.com")
    report = cross_mix.payment_customer_credit_band_status(conn, *DEC)
    expect_rows(report, "bands", "credit_band", {
        "200_plus": {"customers": 1, "payments": 1, "completed": 1},
        "zero": {"customers": 1, "payments": 1, "failed": 1, "failure_permille": 1000},
        "50_to_199": {"customers": 1, "payments": 0},
    }, payments=2)
