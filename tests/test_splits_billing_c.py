"""Split reports in splits_billing_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_billing_c
from voltline.store import Record


def test_rm11_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rm11_payment = make(conn, 'payment', customer_id=rid(network['customer']),
        amount_cents=100000, method='card', received_at='2026-12-01T10:00:00Z',
        reference='RM11-PAY')
    make(conn, "refund", requested_at='2026-12-11T10:00:00Z', status='approved',
        amount_cents=3004, payment_id=rid(rm11_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-12-12T11:00:00Z', status='requested',
        amount_cents=6008, payment_id=rid(rm11_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-11-11T12:00:00Z', status='approved',
        amount_cents=150012, payment_id=rid(rm11_payment), customer_id=rid(network['customer']),
        method='original')
    report = splits_billing_c.refund_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "refund_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_payments': 1, 'requested_records': 1,
            'approved_records': 1, 'total_amount_cents': 9012},
        '2026-11': {'records': 1, 'distinct_payments': 1, 'requested_records': 0,
            'approved_records': 1, 'total_amount_cents': 150012}},
        records=3, total_amount_cents=159024, count=2)

def test_rw13_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rw13_payment = make(conn, 'payment', customer_id=rid(network['customer']),
        amount_cents=100000, method='card', received_at='2026-12-01T10:00:00Z',
        reference='RW13-PAY')
    make(conn, "refund", requested_at='2026-12-07T10:00:00Z', status='approved',
        amount_cents=3004, payment_id=rid(rw13_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-12-14T11:00:00Z', status='requested',
        amount_cents=6008, payment_id=rid(rw13_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-12-11T12:00:00Z', status='approved',
        amount_cents=150012, payment_id=rid(rw13_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-11-16T10:00:00Z', status='approved',
        amount_cents=150012, payment_id=rid(rw13_payment), customer_id=rid(network['customer']),
        method='original')
    report = splits_billing_c.refund_weekday_split(conn, *DEC)
    expect_rows(report, "refund_weekday_rows", "weekday",
        {
        'monday': {'records': 2, 'distinct_payments': 1, 'requested_records': 1,
            'approved_records': 1, 'total_amount_cents': 9012},
        'friday': {'records': 1, 'distinct_payments': 1, 'requested_records': 0,
            'approved_records': 1, 'total_amount_cents': 150012}},
        records=3, total_amount_cents=159024, count=7, zero='tuesday')

def test_rdp14_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rdp14_payment = make(conn, 'payment', customer_id=rid(network['customer']),
        amount_cents=100000, method='card', received_at='2026-12-01T10:00:00Z',
        reference='RDP14-PAY')
    make(conn, "refund", requested_at='2026-12-11T09:00:00Z', status='approved',
        amount_cents=3005, payment_id=rid(rdp14_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-12-11T10:00:00Z', status='requested',
        amount_cents=6010, payment_id=rid(rdp14_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-12-11T17:00:00Z', status='approved',
        amount_cents=150015, payment_id=rid(rdp14_payment), customer_id=rid(network['customer']),
        method='original')
    make(conn, "refund", requested_at='2026-11-16T10:00:00Z', status='approved',
        amount_cents=150015, payment_id=rid(rdp14_payment), customer_id=rid(network['customer']),
        method='original')
    report = splits_billing_c.refund_day_part_split(conn, *DEC)
    expect_rows(report, "refund_day_part_rows", "day_part",
        {
        'morning': {'records': 2, 'distinct_payments': 1, 'requested_records': 1,
            'approved_records': 1, 'total_amount_cents': 9015},
        'afternoon': {'records': 1, 'distinct_payments': 1, 'requested_records': 0,
            'approved_records': 1, 'total_amount_cents': 150015}},
        records=3, total_amount_cents=159030, count=4, zero='night')

