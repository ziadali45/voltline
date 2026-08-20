"""Split reports in splits_billing over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, issued_invoice, make, make_many, rid
from voltline.domain import splits_billing
from voltline.store import Record


def test_cns17_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cns17_invoice = issued_invoice(conn, network)
    make_many(
        conn,
        "credit_note",
        {"status": "draft", "issued_on": "2026-12-13", "amount_cents": 5003},
        {"status": "issued", "issued_on": "2026-12-14", "amount_cents": 10006},
        {"status": "issued", "issued_on": "2026-12-15", "amount_cents": 250009},
        {"status": "issued", "issued_on": "2026-11-18", "amount_cents": 250009},
        invoice_id=rid(cns17_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    report = splits_billing.credit_note_status_split(conn, *DEC)
    expect_rows(
        report,
        "credit_note_status_rows",
        "status",
        {
            "draft": {"records": 1, "distinct_invoices": 1, "total_amount_cents": 5003},
            "issued": {"records": 2, "distinct_invoices": 1, "total_amount_cents": 260015},
        },
        records=3,
        total_amount_cents=265018,
        count=4,
        zero="applied",
    )


def test_cnr17_reason(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnr17_invoice = issued_invoice(conn, network)
    make(
        conn,
        "credit_note",
        reason="goodwill",
        issued_on="2026-12-10",
        status="draft",
        amount_cents=2003,
        invoice_id=rid(cnr17_invoice),
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "credit_note",
        reason="goodwill",
        issued_on="2026-12-11",
        status="issued",
        amount_cents=4006,
        invoice_id=rid(cnr17_invoice),
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "credit_note",
        reason="billing_error",
        issued_on="2026-12-12",
        status="draft",
        amount_cents=100009,
        invoice_id=rid(cnr17_invoice),
        customer_id=rid(network["customer"]),
    )
    make(
        conn,
        "credit_note",
        reason="billing_error",
        issued_on="2026-11-15",
        status="draft",
        amount_cents=100009,
        invoice_id=rid(cnr17_invoice),
        customer_id=rid(network["customer"]),
    )
    report = splits_billing.credit_note_reason_split(conn, *DEC)
    expect_rows(
        report,
        "credit_note_reason_rows",
        "reason",
        {
            "goodwill": {
                "records": 2,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_amount_cents": 6009,
            },
            "billing_error": {
                "records": 1,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_amount_cents": 100009,
            },
        },
        records=3,
        total_amount_cents=106018,
        count=5,
        zero="outage",
    )


def test_cnacb28_amount_cents_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnacb28_invoice = issued_invoice(conn, network)
    make_many(
        conn,
        "credit_note",
        {"amount_cents": 1000, "issued_on": "2026-12-10", "status": "draft"},
        {"amount_cents": 2000, "issued_on": "2026-12-11", "status": "issued"},
        {"amount_cents": 54000, "issued_on": "2026-12-12", "status": "draft"},
        {"amount_cents": 54000, "issued_on": "2026-11-15", "status": "draft"},
        invoice_id=rid(cnacb28_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    report = splits_billing.credit_note_amount_cents_band_split(conn, *DEC)
    expect_rows(
        report,
        "credit_note_amount_cents_band_rows",
        "amount_cents_band",
        {
            "under_5000c": {
                "records": 2,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_amount_cents": 3000,
            },
            "20000_plus_c": {
                "records": 1,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 0,
                "total_amount_cents": 54000,
            },
        },
        records=3,
        total_amount_cents=57000,
        count=3,
        zero="5000_to_19999c",
    )


def test_cncs26_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cncs26_invoice = issued_invoice(conn, network)
    cncs26_cust_b = make(conn, "customer", status="suspended")
    cncs26_invoice_b = make(
        conn,
        "invoice",
        customer_id=rid(cncs26_cust_b),
        status="issued",
        period_start="2026-12-01",
        period_end="2026-12-31",
    )
    make(
        conn,
        "credit_note",
        issued_on="2026-12-13",
        status="issued",
        amount_cents=5000,
        invoice_id=rid(cncs26_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    make(
        conn,
        "credit_note",
        issued_on="2026-12-14",
        status="draft",
        amount_cents=10000,
        invoice_id=rid(cncs26_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    make(
        conn,
        "credit_note",
        issued_on="2026-12-15",
        status="issued",
        amount_cents=250000,
        invoice_id=rid(cncs26_invoice_b),
        customer_id=rid(cncs26_cust_b),
        reason="goodwill",
    )
    make(
        conn,
        "credit_note",
        issued_on="2026-11-18",
        status="issued",
        amount_cents=250000,
        invoice_id=rid(cncs26_invoice_b),
        customer_id=rid(cncs26_cust_b),
        reason="goodwill",
    )
    report = splits_billing.credit_note_customer_status_split(conn, *DEC)
    expect_rows(
        report,
        "credit_note_customer_status_rows",
        "customer_status",
        {
            "active": {
                "records": 2,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_amount_cents": 15000,
            },
            "suspended": {
                "records": 1,
                "distinct_invoices": 1,
                "draft_records": 0,
                "issued_records": 1,
                "total_amount_cents": 250000,
            },
        },
        records=3,
        total_amount_cents=265000,
        count=3,
        zero="closed",
    )


def test_cnm16_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnm16_invoice = issued_invoice(conn, network)
    make_many(
        conn,
        "credit_note",
        {"issued_on": "2026-12-11", "status": "issued", "amount_cents": 3003},
        {"issued_on": "2026-12-12", "status": "draft", "amount_cents": 6006},
        {"issued_on": "2026-11-11", "status": "issued", "amount_cents": 150009},
        invoice_id=rid(cnm16_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    report = splits_billing.credit_note_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "credit_note_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_amount_cents": 9009,
            },
            "2026-11": {
                "records": 1,
                "distinct_invoices": 1,
                "draft_records": 0,
                "issued_records": 1,
                "total_amount_cents": 150009,
            },
        },
        records=3,
        total_amount_cents=159018,
        count=2,
    )


def test_cnw18_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnw18_invoice = issued_invoice(conn, network)
    make_many(
        conn,
        "credit_note",
        {"issued_on": "2026-12-07", "status": "issued", "amount_cents": 3003},
        {"issued_on": "2026-12-14", "status": "draft", "amount_cents": 6006},
        {"issued_on": "2026-12-11", "status": "issued", "amount_cents": 150009},
        {"issued_on": "2026-11-16", "status": "issued", "amount_cents": 150009},
        invoice_id=rid(cnw18_invoice),
        customer_id=rid(network["customer"]),
        reason="goodwill",
    )
    report = splits_billing.credit_note_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "credit_note_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_invoices": 1,
                "draft_records": 1,
                "issued_records": 1,
                "total_amount_cents": 9009,
            },
            "friday": {
                "records": 1,
                "distinct_invoices": 1,
                "draft_records": 0,
                "issued_records": 1,
                "total_amount_cents": 150009,
            },
        },
        records=3,
        total_amount_cents=159018,
        count=7,
        zero="tuesday",
    )
