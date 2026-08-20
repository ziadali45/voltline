"""Split reports in splits_billing_d over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_billing_d
from voltline.store import Record


def test_ics22_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ics22_cust_b = make(conn, "customer", status="suspended")
    make(
        conn,
        "invoice",
        period_start="2026-12-12",
        status="draft",
        tax_bps=20,
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "invoice",
        period_start="2026-12-13",
        status="issued",
        tax_bps=540,
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "invoice",
        period_start="2026-12-14",
        status="draft",
        tax_bps=2560,
        customer_id=rid(ics22_cust_b),
        period_end="2026-12-31",
    )
    make(
        conn,
        "invoice",
        period_start="2026-11-17",
        status="draft",
        tax_bps=2560,
        customer_id=rid(ics22_cust_b),
        period_end="2026-12-31",
    )
    report = splits_billing_d.invoice_customer_status_split(conn, *DEC)
    expect_rows(
        report,
        "invoice_customer_status_rows",
        "customer_status",
        {
            "active": {
                "records": 2,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_tax_bps": 560,
            },
            "suspended": {
                "records": 1,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_tax_bps": 2560,
            },
        },
        records=3,
        total_tax_bps=3120,
        count=3,
        zero="closed",
    )


def test_im12_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "invoice",
        {"period_start": "2026-12-10", "status": "draft", "tax_bps": 0},
        {"period_start": "2026-12-11", "status": "issued", "tax_bps": 500},
        {"period_start": "2026-11-10", "status": "draft", "tax_bps": 2500},
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    report = splits_billing_d.invoice_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "invoice_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_tax_bps": 500,
            },
            "2026-11": {
                "records": 1,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_tax_bps": 2500,
            },
        },
        records=3,
        total_tax_bps=3000,
        count=2,
    )


def test_iw14_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "invoice",
        {"period_start": "2026-12-07", "status": "draft", "tax_bps": 0},
        {"period_start": "2026-12-14", "status": "issued", "tax_bps": 500},
        {"period_start": "2026-12-11", "status": "draft", "tax_bps": 2500},
        {"period_start": "2026-11-15", "status": "draft", "tax_bps": 2500},
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    report = splits_billing_d.invoice_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "invoice_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_tax_bps": 500,
            },
            "friday": {
                "records": 1,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_tax_bps": 2500,
            },
        },
        records=3,
        total_tax_bps=3000,
        count=7,
        zero="tuesday",
    )


def test_iab15_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "invoice",
        {"period_start": "2026-12-28", "status": "draft", "tax_bps": 0},
        {"period_start": "2026-12-27", "status": "issued", "tax_bps": 500},
        {"period_start": "2026-11-20", "status": "draft", "tax_bps": 2500},
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    report = splits_billing_d.invoice_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "invoice_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_tax_bps": 500,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_tax_bps": 2500,
            },
        },
        records=3,
        total_tax_bps=3000,
        count=4,
        zero="7_to_29d",
    )


def test_ps13_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "payment",
        {"status": "pending", "received_at": "2026-12-13T10:00:00Z", "amount_cents": 2500},
        {"status": "completed", "received_at": "2026-12-14T11:00:00Z", "amount_cents": 4000},
        {"status": "completed", "received_at": "2026-12-15T12:00:00Z", "amount_cents": 250000},
        {"status": "completed", "received_at": "2026-11-18T10:00:00Z", "amount_cents": 250000},
        customer_id=rid(network["customer"]),
        method="card",
    )
    report = splits_billing_d.payment_status_split(conn, *DEC)
    expect_rows(
        report,
        "payment_status_rows",
        "status",
        {
            "pending": {"records": 1, "distinct_customers": 1, "total_amount_cents": 2500},
            "completed": {"records": 2, "distinct_customers": 1, "total_amount_cents": 254000},
        },
        records=3,
        total_amount_cents=256500,
        count=4,
        zero="failed",
    )


def test_pm13_method(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "payment",
        method="card",
        received_at="2026-12-13T10:00:00Z",
        status="completed",
        amount_cents=2500,
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "payment",
        method="bank_transfer",
        received_at="2026-12-14T11:00:00Z",
        status="pending",
        amount_cents=4000,
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "payment",
        method="bank_transfer",
        received_at="2026-12-15T12:00:00Z",
        status="completed",
        amount_cents=250000,
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "payment",
        method="bank_transfer",
        received_at="2026-11-18T10:00:00Z",
        status="completed",
        amount_cents=250000,
        customer_id=rid(network["customer"]),
    )
    report = splits_billing_d.payment_method_split(conn, *DEC)
    expect_rows(
        report,
        "payment_method_rows",
        "method",
        {
            "card": {
                "records": 1,
                "distinct_customers": 1,
                "pending_records": 0,
                "completed_records": 1,
                "total_amount_cents": 2500,
            },
            "bank_transfer": {
                "records": 2,
                "distinct_customers": 1,
                "pending_records": 1,
                "completed_records": 1,
                "total_amount_cents": 254000,
            },
        },
        records=3,
        total_amount_cents=256500,
        count=4,
        zero="wallet",
    )
