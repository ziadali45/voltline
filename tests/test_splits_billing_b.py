"""Split reports in splits_billing_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, issued_invoice, make, rid
from voltline.domain import splits_billing_b
from voltline.store import Record


def test_cnab19_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cnab19_invoice = issued_invoice(conn, network)
    make(conn, "credit_note", issued_on='2026-12-27', status='issued', amount_cents=3002,
        invoice_id=rid(cnab19_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", issued_on='2026-12-26', status='draft', amount_cents=6004,
        invoice_id=rid(cnab19_invoice), customer_id=rid(network['customer']), reason='goodwill')
    make(conn, "credit_note", issued_on='2026-11-19', status='issued', amount_cents=150006,
        invoice_id=rid(cnab19_invoice), customer_id=rid(network['customer']), reason='goodwill')
    report = splits_billing_b.credit_note_age_band_split(conn, date(2026, 12, 31))
    expect_rows(report, "credit_note_age_band_rows", "age_band",
        {
        'under_7d': {'records': 2, 'distinct_invoices': 1, 'draft_records': 1,
            'issued_records': 1, 'total_amount_cents': 9006},
        '30_to_89d': {'records': 1, 'distinct_invoices': 1, 'draft_records': 0,
            'issued_records': 1, 'total_amount_cents': 150006}},
        records=3, total_amount_cents=159012, count=4, zero='7_to_29d')

def test_rs12_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rs12_payment = make(conn, 'payment', customer_id=rid(network['customer']),
        amount_cents=100000, method='card', received_at='2026-12-01T10:00:00Z',
        reference='RS12-PAY')
    make(conn, "refund", status='requested', requested_at='2026-12-11T10:00:00Z',
        amount_cents=3004, payment_id=rid(rs12_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", status='approved', requested_at='2026-12-12T11:00:00Z',
        amount_cents=6008, payment_id=rid(rs12_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", status='approved', requested_at='2026-12-13T12:00:00Z',
        amount_cents=150012, payment_id=rid(rs12_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", status='approved', requested_at='2026-11-16T10:00:00Z',
        amount_cents=150012, payment_id=rid(rs12_payment), customer_id=rid(network['customer']),
        method='original')
    report = splits_billing_b.refund_status_split(conn, *DEC)
    expect_rows(report, "refund_status_rows", "status",
        {
        'requested': {'records': 1, 'distinct_payments': 1, 'total_amount_cents': 3004},
        'approved': {'records': 2, 'distinct_payments': 1, 'total_amount_cents': 156020}},
        records=3, total_amount_cents=159024, count=5, zero='processed')

def test_rm12_method(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rm12_payment = make(conn, 'payment', customer_id=rid(network['customer']),
        amount_cents=100000, method='card', received_at='2026-12-01T10:00:00Z',
        reference='RM12-PAY')
    make(conn, "refund", method='original', requested_at='2026-12-10T10:00:00Z',
        status='requested', amount_cents=2004, payment_id=rid(rm12_payment),
        customer_id=rid(network['customer']))
    make(conn, "refund", method='original', requested_at='2026-12-11T11:00:00Z',
        status='approved', amount_cents=4008, payment_id=rid(rm12_payment),
        customer_id=rid(network['customer']))
    make(conn, "refund", method='card', requested_at='2026-12-12T12:00:00Z', status='requested',
        amount_cents=100012, payment_id=rid(rm12_payment), customer_id=rid(network['customer']))
    make(conn, "refund", method='card', requested_at='2026-11-15T10:00:00Z', status='requested',
        amount_cents=100012, payment_id=rid(rm12_payment), customer_id=rid(network['customer']))
    report = splits_billing_b.refund_method_split(conn, *DEC)
    expect_rows(report, "refund_method_rows", "method",
        {
        'original': {'records': 2, 'distinct_payments': 1, 'requested_records': 1,
            'approved_records': 1, 'total_amount_cents': 6012},
        'card': {'records': 1, 'distinct_payments': 1, 'requested_records': 1,
            'approved_records': 0, 'total_amount_cents': 100012}},
        records=3, total_amount_cents=106024, count=4, zero='bank_transfer')

