"""Split reports in splits_billing over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, issued_invoice, make, rid
from voltline.domain import splits_billing
from voltline.store import Record


def test_cns17_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cns17_invoice = issued_invoice(conn, network)
    make(conn, "credit_note", status='draft', issued_on='2026-12-13', amount_cents=5003,
        invoice_id=rid(cns17_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", status='issued', issued_on='2026-12-14', amount_cents=10006,
        invoice_id=rid(cns17_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", status='issued', issued_on='2026-12-15', amount_cents=250009,
        invoice_id=rid(cns17_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", status='issued', issued_on='2026-11-18', amount_cents=250009,
        invoice_id=rid(cns17_invoice), customer_id=rid(network['customer']), reason='goodwill')
    report = splits_billing.credit_note_status_split(conn, *DEC)
    expect_rows(report, "credit_note_status_rows", "status",
        {
        'draft': {'records': 1, 'distinct_invoices': 1, 'total_amount_cents': 5003},
        'issued': {'records': 2, 'distinct_invoices': 1, 'total_amount_cents': 260015}},
        records=3, total_amount_cents=265018, count=4, zero='applied')

def test_cnr17_reason(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnr17_invoice = issued_invoice(conn, network)
    make(conn, "credit_note", reason='goodwill', issued_on='2026-12-10', status='draft',
        amount_cents=2003, invoice_id=rid(cnr17_invoice), customer_id=rid(network['customer']))
    make(conn, "credit_note", reason='goodwill', issued_on='2026-12-11', status='issued',
        amount_cents=4006, invoice_id=rid(cnr17_invoice), customer_id=rid(network['customer']))
    make(conn, "credit_note", reason='billing_error', issued_on='2026-12-12', status='draft',
        amount_cents=100009, invoice_id=rid(cnr17_invoice), customer_id=rid(network['customer']))
    make(conn, "credit_note", reason='billing_error', issued_on='2026-11-15', status='draft',
        amount_cents=100009, invoice_id=rid(cnr17_invoice), customer_id=rid(network['customer']))
    report = splits_billing.credit_note_reason_split(conn, *DEC)
    expect_rows(report, "credit_note_reason_rows", "reason",
        {
        'goodwill': {'records': 2, 'distinct_invoices': 1, 'draft_records': 1,
            'issued_records': 1, 'total_amount_cents': 6009},
        'billing_error': {'records': 1, 'distinct_invoices': 1, 'draft_records': 1,
            'issued_records': 0, 'total_amount_cents': 100009}},
        records=3, total_amount_cents=106018, count=5, zero='outage')

def test_cnacb28_amount_cents_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnacb28_invoice = issued_invoice(conn, network)
    make(conn, "credit_note", amount_cents=1000, issued_on='2026-12-10', status='draft',
        invoice_id=rid(cnacb28_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", amount_cents=2000, issued_on='2026-12-11', status='issued',
        invoice_id=rid(cnacb28_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", amount_cents=54000, issued_on='2026-12-12', status='draft',
        invoice_id=rid(cnacb28_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", amount_cents=54000, issued_on='2026-11-15', status='draft',
        invoice_id=rid(cnacb28_invoice), customer_id=rid(network['customer']), reason='goodwill')
    report = splits_billing.credit_note_amount_cents_band_split(conn, *DEC)
    expect_rows(report, "credit_note_amount_cents_band_rows", "amount_cents_band",
        {
        'under_5000c': {'records': 2, 'distinct_invoices': 1, 'draft_records': 1,
            'issued_records': 1, 'total_amount_cents': 3000},
        '20000_plus_c': {'records': 1, 'distinct_invoices': 1, 'draft_records': 1,
            'issued_records': 0, 'total_amount_cents': 54000}},
        records=3, total_amount_cents=57000, count=3, zero='5000_to_19999c')

