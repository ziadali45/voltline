"""Split reports in splits_booking over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_booking
from voltline.store import Record


def test_rs17_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "reservation", status='booked', starts_at='2026-12-10T10:00:00Z',
        hold_fee_cents=102, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-12T12:00:00Z')
    make(conn, "reservation", status='booked', starts_at='2026-12-11T11:00:00Z',
        hold_fee_cents=164, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-13T12:00:00Z')
    make(conn, "reservation", status='checked_in', starts_at='2026-12-12T12:00:00Z',
        hold_fee_cents=4006, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-14T12:00:00Z')
    make(conn, "reservation", status='checked_in', starts_at='2026-11-15T10:00:00Z',
        hold_fee_cents=4006, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-14T12:00:00Z')
    report = splits_booking.reservation_status_split(conn, *DEC)
    expect_rows(report, "reservation_status_rows", "status",
        {
        'booked': {'records': 2, 'distinct_connectors': 1, 'total_hold_fee_cents': 266},
        'checked_in': {'records': 1, 'distinct_connectors': 1, 'total_hold_fee_cents': 4006}},
        records=3, total_hold_fee_cents=4272, count=6, zero='completed')

def test_rhfcb30_hold_fee_cents_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "reservation", hold_fee_cents=66, starts_at='2026-12-11T10:00:00Z',
        status='checked_in', connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-13T12:00:00Z')
    make(conn, "reservation", hold_fee_cents=2200, starts_at='2026-12-12T11:00:00Z',
        status='booked', connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-14T12:00:00Z')
    make(conn, "reservation", hold_fee_cents=2300, starts_at='2026-12-13T12:00:00Z',
        status='checked_in', connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-15T12:00:00Z')
    make(conn, "reservation", hold_fee_cents=2300, starts_at='2026-11-16T10:00:00Z',
        status='checked_in', connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-15T12:00:00Z')
    report = splits_booking.reservation_hold_fee_cents_band_split(conn, *DEC)
    expect_rows(report, "reservation_hold_fee_cents_band_rows", "hold_fee_cents_band",
        {
        'under_100c': {'records': 1, 'distinct_connectors': 1, 'booked_records': 0,
            'checked_in_records': 1, 'total_hold_fee_cents': 66},
        '1000_plus_c': {'records': 2, 'distinct_connectors': 1, 'booked_records': 1,
            'checked_in_records': 1, 'total_hold_fee_cents': 4500}},
        records=3, total_hold_fee_cents=4566, count=3, zero='100_to_999c')

def test_rcs26_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rcs26_cust_b = make(conn, 'customer', status='suspended')
    make(conn, "reservation", starts_at='2026-12-10T10:00:00Z', status='booked',
        hold_fee_cents=106, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-12T12:00:00Z')
    make(conn, "reservation", starts_at='2026-12-11T11:00:00Z', status='checked_in',
        hold_fee_cents=172, connector_id=rid(network['connector']),
        customer_id=rid(network['customer']), ends_at='2026-12-13T12:00:00Z')
    make(conn, "reservation", starts_at='2026-12-12T12:00:00Z', status='booked',
        hold_fee_cents=4018, connector_id=rid(network['connector']),
        customer_id=rid(rcs26_cust_b), ends_at='2026-12-14T12:00:00Z')
    make(conn, "reservation", starts_at='2026-11-15T10:00:00Z', status='booked',
        hold_fee_cents=4018, connector_id=rid(network['connector']),
        customer_id=rid(rcs26_cust_b), ends_at='2026-12-14T12:00:00Z')
    report = splits_booking.reservation_customer_status_split(conn, *DEC)
    expect_rows(report, "reservation_customer_status_rows", "customer_status",
        {
        'active': {'records': 2, 'distinct_connectors': 1, 'booked_records': 1,
            'checked_in_records': 1, 'total_hold_fee_cents': 278},
        'suspended': {'records': 1, 'distinct_connectors': 1, 'booked_records': 1,
            'checked_in_records': 0, 'total_hold_fee_cents': 4018}},
        records=3, total_hold_fee_cents=4296, count=3, zero='closed')

