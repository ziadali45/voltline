"""Split reports in splits_billing_e over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_billing_e
from voltline.store import Record


def test_pacb24_amount_cents_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "payment", amount_cents=500, received_at='2026-12-10T10:00:00Z', status='pending',
        customer_id=rid(network['customer']), method='card')
    make(conn, "payment", amount_cents=800, received_at='2026-12-11T11:00:00Z',
        status='completed', customer_id=rid(network['customer']), method='card')
    make(conn, "payment", amount_cents=52000, received_at='2026-12-12T12:00:00Z',
        status='pending', customer_id=rid(network['customer']), method='card')
    make(conn, "payment", amount_cents=52000, received_at='2026-11-15T10:00:00Z',
        status='pending', customer_id=rid(network['customer']), method='card')
    report = splits_billing_e.payment_amount_cents_band_split(conn, *DEC)
    expect_rows(report, "payment_amount_cents_band_rows", "amount_cents_band",
        {
        'under_1000c': {'records': 2, 'distinct_customers': 1, 'pending_records': 1,
            'completed_records': 1, 'total_amount_cents': 1300},
        '10000_plus_c': {'records': 1, 'distinct_customers': 1, 'pending_records': 1,
            'completed_records': 0, 'total_amount_cents': 52000}},
        records=3, total_amount_cents=53300, count=3, zero='1000_to_9999c')

def test_pcs22_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pcs22_cust_b = make(conn, 'customer', status='suspended')
    make(conn, "payment", received_at='2026-12-13T10:00:00Z', status='completed',
        amount_cents=2504, customer_id=rid(network['customer']), method='card')
    make(conn, "payment", received_at='2026-12-14T11:00:00Z', status='pending', amount_cents=4008,
        customer_id=rid(network['customer']), method='card')
    make(conn, "payment", received_at='2026-12-15T12:00:00Z', status='completed',
        amount_cents=250012, customer_id=rid(pcs22_cust_b), method='card')
    make(conn, "payment", received_at='2026-11-18T10:00:00Z', status='completed',
        amount_cents=250012, customer_id=rid(pcs22_cust_b), method='card')
    report = splits_billing_e.payment_customer_status_split(conn, *DEC)
    expect_rows(report, "payment_customer_status_rows", "customer_status",
        {
        'active': {'records': 2, 'distinct_customers': 1, 'pending_records': 1,
            'completed_records': 1, 'total_amount_cents': 6512},
        'suspended': {'records': 1, 'distinct_customers': 1, 'pending_records': 0,
            'completed_records': 1, 'total_amount_cents': 250012}},
        records=3, total_amount_cents=256524, count=3, zero='closed')

def test_pm12_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "payment", received_at='2026-12-11T10:00:00Z', status='completed',
        amount_cents=1500, customer_id=rid(network['customer']), method='card')
    make(conn, "payment", received_at='2026-12-12T11:00:00Z', status='pending', amount_cents=2400,
        customer_id=rid(network['customer']), method='card')
    make(conn, "payment", received_at='2026-11-11T12:00:00Z', status='completed',
        amount_cents=150000, customer_id=rid(network['customer']), method='card')
    report = splits_billing_e.payment_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "payment_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_customers': 1, 'pending_records': 1,
            'completed_records': 1, 'total_amount_cents': 3900},
        '2026-11': {'records': 1, 'distinct_customers': 1, 'pending_records': 0,
            'completed_records': 1, 'total_amount_cents': 150000}},
        records=3, total_amount_cents=153900, count=2)

