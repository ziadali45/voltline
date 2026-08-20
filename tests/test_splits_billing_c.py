"""Split reports in splits_billing_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_billing_c
from voltline.store import Record


def test_rm11_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rm11_payment = make(
        conn,
        "payment",
        customer_id=rid(network["customer"]),
        amount_cents=100000,
        method="card",
        received_at="2026-12-01T10:00:00Z",
        reference="RM11-PAY",
    )
    make_many(
        conn,
        "refund",
        {"requested_at": "2026-12-11T10:00:00Z", "status": "approved", "amount_cents": 3004},
        {"requested_at": "2026-12-12T11:00:00Z", "status": "requested", "amount_cents": 6008},
        {"requested_at": "2026-11-11T12:00:00Z", "status": "approved", "amount_cents": 150012},
        payment_id=rid(rm11_payment),
        customer_id=rid(network["customer"]),
        method="original",
    )
    report = splits_billing_c.refund_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "refund_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_payments": 1,
                "requested_records": 1,
                "approved_records": 1,
                "total_amount_cents": 9012,
            },
            "2026-11": {
                "records": 1,
                "distinct_payments": 1,
                "requested_records": 0,
                "approved_records": 1,
                "total_amount_cents": 150012,
            },
        },
        records=3,
        total_amount_cents=159024,
        count=2,
    )


def test_rw13_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rw13_payment = make(
        conn,
        "payment",
        customer_id=rid(network["customer"]),
        amount_cents=100000,
        method="card",
        received_at="2026-12-01T10:00:00Z",
        reference="RW13-PAY",
    )
    make_many(
        conn,
        "refund",
        {"requested_at": "2026-12-07T10:00:00Z", "status": "approved", "amount_cents": 3004},
        {"requested_at": "2026-12-14T11:00:00Z", "status": "requested", "amount_cents": 6008},
        {"requested_at": "2026-12-11T12:00:00Z", "status": "approved", "amount_cents": 150012},
        {"requested_at": "2026-11-16T10:00:00Z", "status": "approved", "amount_cents": 150012},
        payment_id=rid(rw13_payment),
        customer_id=rid(network["customer"]),
        method="original",
    )
    report = splits_billing_c.refund_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "refund_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_payments": 1,
                "requested_records": 1,
                "approved_records": 1,
                "total_amount_cents": 9012,
            },
            "friday": {
                "records": 1,
                "distinct_payments": 1,
                "requested_records": 0,
                "approved_records": 1,
                "total_amount_cents": 150012,
            },
        },
        records=3,
        total_amount_cents=159024,
        count=7,
        zero="tuesday",
    )


def test_rdp14_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rdp14_payment = make(
        conn,
        "payment",
        customer_id=rid(network["customer"]),
        amount_cents=100000,
        method="card",
        received_at="2026-12-01T10:00:00Z",
        reference="RDP14-PAY",
    )
    make_many(
        conn,
        "refund",
        {"requested_at": "2026-12-11T09:00:00Z", "status": "approved", "amount_cents": 3005},
        {"requested_at": "2026-12-11T10:00:00Z", "status": "requested", "amount_cents": 6010},
        {"requested_at": "2026-12-11T17:00:00Z", "status": "approved", "amount_cents": 150015},
        {"requested_at": "2026-11-16T10:00:00Z", "status": "approved", "amount_cents": 150015},
        payment_id=rid(rdp14_payment),
        customer_id=rid(network["customer"]),
        method="original",
    )
    report = splits_billing_c.refund_day_part_split(conn, *DEC)
    expect_rows(
        report,
        "refund_day_part_rows",
        "day_part",
        {
            "morning": {
                "records": 2,
                "distinct_payments": 1,
                "requested_records": 1,
                "approved_records": 1,
                "total_amount_cents": 9015,
            },
            "afternoon": {
                "records": 1,
                "distinct_payments": 1,
                "requested_records": 0,
                "approved_records": 1,
                "total_amount_cents": 150015,
            },
        },
        records=3,
        total_amount_cents=159030,
        count=4,
        zero="night",
    )


def test_rab14_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rab14_payment = make(
        conn,
        "payment",
        customer_id=rid(network["customer"]),
        amount_cents=100000,
        method="card",
        received_at="2026-12-01T10:00:00Z",
        reference="RAB14-PAY",
    )
    make_many(
        conn,
        "refund",
        {"requested_at": "2026-12-28T10:00:00Z", "status": "requested", "amount_cents": 4003},
        {"requested_at": "2026-12-27T11:00:00Z", "status": "approved", "amount_cents": 8006},
        {"requested_at": "2026-11-20T12:00:00Z", "status": "requested", "amount_cents": 200009},
        payment_id=rid(rab14_payment),
        customer_id=rid(network["customer"]),
        method="original",
    )
    report = splits_billing_c.refund_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "refund_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_payments": 1,
                "requested_records": 1,
                "approved_records": 1,
                "total_amount_cents": 12009,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_payments": 1,
                "requested_records": 1,
                "approved_records": 0,
                "total_amount_cents": 200009,
            },
        },
        records=3,
        total_amount_cents=212018,
        count=4,
        zero="7_to_29d",
    )


def test_is13_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "invoice",
        {"status": "draft", "period_start": "2026-12-12", "tax_bps": 20},
        {"status": "draft", "period_start": "2026-12-13", "tax_bps": 540},
        {"status": "issued", "period_start": "2026-12-14", "tax_bps": 2560},
        {"status": "issued", "period_start": "2026-11-17", "tax_bps": 2560},
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    report = splits_billing_c.invoice_status_split(conn, *DEC)
    expect_rows(
        report,
        "invoice_status_rows",
        "status",
        {
            "draft": {"records": 2, "distinct_customers": 1, "total_tax_bps": 560},
            "issued": {"records": 1, "distinct_customers": 1, "total_tax_bps": 2560},
        },
        records=3,
        total_tax_bps=3120,
        count=5,
        zero="paid",
    )


def test_itbb19_tax_bps_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "invoice",
        {"tax_bps": 999, "period_start": "2026-12-13", "status": "issued"},
        {"tax_bps": 3300, "period_start": "2026-12-14", "status": "draft"},
        {"tax_bps": 3500, "period_start": "2026-12-15", "status": "issued"},
        {"tax_bps": 3500, "period_start": "2026-11-18", "status": "issued"},
        customer_id=rid(network["customer"]),
        period_end="2026-12-31",
    )
    report = splits_billing_c.invoice_tax_bps_band_split(conn, *DEC)
    expect_rows(
        report,
        "invoice_tax_bps_band_rows",
        "tax_bps_band",
        {
            "under_1000bps": {
                "records": 1,
                "distinct_customers": 1,
                "draft_records": 0,
                "issued_records": 1,
                "total_tax_bps": 999,
            },
            "2000_plus_bps": {
                "records": 2,
                "distinct_customers": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_tax_bps": 6800,
            },
        },
        records=3,
        total_tax_bps=7799,
        count=3,
        zero="1000_to_1999bps",
    )
