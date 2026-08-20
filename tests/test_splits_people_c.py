"""Split reports in splits_people_c over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_people_c
from voltline.store import Record


def test_nc19_channel(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "notification",
        {"channel": "email", "status": "queued", "payload_summary": "nc19 payload 1"},
        {"channel": "email", "status": "sent", "payload_summary": "nc19 payload 2"},
        {"channel": "sms", "status": "queued", "payload_summary": "nc19 payload 3"},
        customer_id=rid(network["customer"]),
        template="receipt",
    )
    report = splits_people_c.notification_channel_split(conn)
    expect_rows(
        report,
        "notification_channel_rows",
        "channel",
        {
            "email": {
                "records": 2,
                "distinct_customers": 1,
                "queued_records": 1,
                "sent_records": 1,
            },
            "sms": {"records": 1, "distinct_customers": 1, "queued_records": 1, "sent_records": 0},
        },
        records=3,
        count=3,
        zero="push",
    )


def test_nt20_template(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "notification",
        {"template": "receipt", "status": "sent", "payload_summary": "nt20 payload 1"},
        {"template": "reminder", "status": "queued", "payload_summary": "nt20 payload 2"},
        {"template": "reminder", "status": "sent", "payload_summary": "nt20 payload 3"},
        customer_id=rid(network["customer"]),
        channel="email",
    )
    report = splits_people_c.notification_template_split(conn)
    expect_rows(
        report,
        "notification_template_rows",
        "template",
        {
            "receipt": {
                "records": 1,
                "distinct_customers": 1,
                "queued_records": 0,
                "sent_records": 1,
            },
            "reminder": {
                "records": 2,
                "distinct_customers": 1,
                "queued_records": 1,
                "sent_records": 1,
            },
        },
        records=3,
    )


def test_ncs27_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ncs27_cust_b = make(conn, "customer", status="suspended")
    make(
        conn,
        "notification",
        status="queued",
        customer_id=rid(network["customer"]),
        channel="email",
        template="receipt",
        payload_summary="ncs27 payload 1",
    )
    make(
        conn,
        "notification",
        status="sent",
        customer_id=rid(network["customer"]),
        channel="email",
        template="receipt",
        payload_summary="ncs27 payload 2",
    )
    make(
        conn,
        "notification",
        status="queued",
        customer_id=rid(ncs27_cust_b),
        channel="email",
        template="receipt",
        payload_summary="ncs27 payload 3",
    )
    report = splits_people_c.notification_customer_status_split(conn)
    expect_rows(
        report,
        "notification_customer_status_rows",
        "customer_status",
        {
            "active": {
                "records": 2,
                "distinct_customers": 1,
                "queued_records": 1,
                "sent_records": 1,
            },
            "suspended": {
                "records": 1,
                "distinct_customers": 1,
                "queued_records": 1,
                "sent_records": 0,
            },
        },
        records=3,
        count=3,
        zero="closed",
    )


def test_aks13_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "api_key",
        {"status": "active", "expires_at": "2026-12-11T10:00:00Z", "label": "aks13-key-1"},
        {"status": "revoked", "expires_at": "2026-12-12T11:00:00Z", "label": "aks13-key-2"},
        {"status": "revoked", "expires_at": "2026-12-13T12:00:00Z", "label": "aks13-key-3"},
        {"status": "revoked", "expires_at": "2026-11-16T10:00:00Z", "label": "aks13-key-3-OUT"},
        customer_id=rid(network["customer"]),
    )
    report = splits_people_c.api_key_status_split(conn, *DEC)
    expect_rows(
        report,
        "api_key_status_rows",
        "status",
        {
            "active": {"records": 1, "distinct_customers": 1},
            "revoked": {"records": 2, "distinct_customers": 1},
        },
        records=3,
        count=3,
        zero="expired",
    )


def test_aks13_scopes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "api_key",
        scopes="read",
        expires_at="2026-12-10T10:00:00Z",
        status="active",
        customer_id=rid(network["customer"]),
        label="aks13-key-1",
    )
    make(
        conn,
        "api_key",
        scopes="read",
        expires_at="2026-12-11T11:00:00Z",
        status="revoked",
        customer_id=rid(network["customer"]),
        label="aks13-key-2",
    )
    make(
        conn,
        "api_key",
        scopes="admin",
        expires_at="2026-12-12T12:00:00Z",
        status="active",
        customer_id=rid(network["customer"]),
        label="aks13-key-3",
    )
    make(
        conn,
        "api_key",
        scopes="admin",
        expires_at="2026-11-15T10:00:00Z",
        status="active",
        customer_id=rid(network["customer"]),
        label="aks13-key-3-OUT",
    )
    report = splits_people_c.api_key_scopes_split(conn, *DEC)
    expect_rows(
        report,
        "api_key_scopes_rows",
        "scopes",
        {
            "read": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "admin": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 0,
            },
        },
        records=3,
    )


def test_akcs22_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    akcs22_cust_b = make(conn, "customer", status="closed")
    make(
        conn,
        "api_key",
        expires_at="2026-12-11T10:00:00Z",
        status="revoked",
        customer_id=rid(network["customer"]),
        label="akcs22-key-1",
    )
    make(
        conn,
        "api_key",
        expires_at="2026-12-12T11:00:00Z",
        status="active",
        customer_id=rid(network["customer"]),
        label="akcs22-key-2",
    )
    make(
        conn,
        "api_key",
        expires_at="2026-12-13T12:00:00Z",
        status="revoked",
        customer_id=rid(akcs22_cust_b),
        label="akcs22-key-3",
    )
    make(
        conn,
        "api_key",
        expires_at="2026-11-16T10:00:00Z",
        status="revoked",
        customer_id=rid(akcs22_cust_b),
        label="akcs22-key-3-OUT",
    )
    report = splits_people_c.api_key_customer_status_split(conn, *DEC)
    expect_rows(
        report,
        "api_key_customer_status_rows",
        "customer_status",
        {
            "active": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "closed": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 0,
                "revoked_records": 1,
            },
        },
        records=3,
        count=3,
        zero="suspended",
    )
