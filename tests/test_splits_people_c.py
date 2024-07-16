"""Split reports in splits_people_c over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make, rid
from voltline.domain import splits_people_c
from voltline.store import Record


def test_nc19_channel(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "notification", channel='email', status='queued',
        customer_id=rid(network['customer']), template='receipt',
        payload_summary='nc19 payload 1')
    make(conn, "notification", channel='email', status='sent',
        customer_id=rid(network['customer']), template='receipt',
        payload_summary='nc19 payload 2')
    make(conn, "notification", channel='sms', status='queued',
        customer_id=rid(network['customer']), template='receipt',
        payload_summary='nc19 payload 3')
    report = splits_people_c.notification_channel_split(conn)
    expect_rows(report, "notification_channel_rows", "channel",
        {
        'email': {'records': 2, 'distinct_customers': 1, 'queued_records': 1,
            'sent_records': 1},
        'sms': {'records': 1, 'distinct_customers': 1, 'queued_records': 1, 'sent_records': 0}},
        records=3, count=3, zero='push')

def test_nt20_template(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "notification", template='receipt', status='sent',
        customer_id=rid(network['customer']), channel='email', payload_summary='nt20 payload 1')
    make(conn, "notification", template='reminder', status='queued',
        customer_id=rid(network['customer']), channel='email', payload_summary='nt20 payload 2')
    make(conn, "notification", template='reminder', status='sent',
        customer_id=rid(network['customer']), channel='email', payload_summary='nt20 payload 3')
    report = splits_people_c.notification_template_split(conn)
    expect_rows(report, "notification_template_rows", "template",
        {
        'receipt': {'records': 1, 'distinct_customers': 1, 'queued_records': 0,
            'sent_records': 1},
        'reminder': {'records': 2, 'distinct_customers': 1, 'queued_records': 1,
            'sent_records': 1}},
        records=3)

def test_ncs27_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ncs27_cust_b = make(conn, 'customer', status='suspended')
    make(conn, "notification", status='queued', customer_id=rid(network['customer']),
        channel='email', template='receipt', payload_summary='ncs27 payload 1')
    make(conn, "notification", status='sent', customer_id=rid(network['customer']),
        channel='email', template='receipt', payload_summary='ncs27 payload 2')
    make(conn, "notification", status='queued', customer_id=rid(ncs27_cust_b), channel='email',
        template='receipt', payload_summary='ncs27 payload 3')
    report = splits_people_c.notification_customer_status_split(conn)
    expect_rows(report, "notification_customer_status_rows", "customer_status",
        {
        'active': {'records': 2, 'distinct_customers': 1, 'queued_records': 1,
            'sent_records': 1},
        'suspended': {'records': 1, 'distinct_customers': 1, 'queued_records': 1,
            'sent_records': 0}},
        records=3, count=3, zero='closed')

