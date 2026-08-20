"""Cross-customer reports: account attributes against money and activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    api_key_for,
    completed_session,
    connector_on,
    expect_rows,
    issued_invoice,
    make,
    notification_for,
    payment_for,
    reservation_on,
    session_on,
    vehicle_for,
)
from voltline.domain import cross_customer
from voltline.store import Record, rid


def test_customer_status_payments(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    payment_for(
        conn,
        network,
        amount_cents=1000,
        method="card",
        status="completed",
        received_at="2026-12-10T12:00:00Z",
    )
    payment_for(
        conn,
        network,
        amount_cents=200,
        method="card",
        status="refunded",
        received_at="2026-12-11T12:00:00Z",
    )
    customer_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "payment",
        customer_id=rid(customer_suspended),
        amount_cents=500,
        method="wallet",
        status="failed",
        received_at="2026-12-12T12:00:00Z",
    )
    report = cross_customer.customer_status_payments(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"customers": 1, "payments": 2, "completed_cents": 1000, "net_cents": 800},
            "suspended": {"failed": 1, "failure_permille": 1000},
            "closed": {"payments": 0},
        },
        payments=3,
        net_cents=800,
    )


def test_customer_joined_cohort_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=17)
    joined = make(conn, "customer", joined_on="2025-06-01")
    completed_session(conn, network, day=11, customer=joined)
    make(conn, "customer", joined_on="2026-01-15")
    report = cross_customer.customer_joined_cohort_sessions(conn, *DEC)
    expect_rows(
        report,
        "cohorts",
        "cohort",
        {
            "unknown": {"customers": 1, "sessions": 1, "active_permille": 1000},
            "2025": {"customers": 1, "active_customers": 1},
            "2026_plus": {"customers": 1, "sessions": 0, "active_permille": 0},
            "pre_2024": {"customers": 0},
        },
        sessions=2,
        customers=3,
    )


def test_vehicle_standard_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vehicle_for(conn, network, connector_standard="ccs", battery_capacity_kwh=75)
    vehicle_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "vehicle",
        customer_id=rid(vehicle_suspended),
        connector_standard="type2",
        battery_capacity_kwh=40,
    )
    report = cross_customer.vehicle_standard_customer_status(conn)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {"vehicles": 1, "suspended_customers": 0, "average_battery_milli_kwh": 75_000},
            "type2": {"vehicles": 1, "suspended_permille": 1000},
            "chademo": {"vehicles": 0},
        },
        vehicles=2,
        suspended_customers=1,
    )


def test_customer_status_api_keys(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    api_key_for(conn, network, label="ops", status="active", scopes="read,admin")
    customer_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "api_key",
        customer_id=rid(customer_suspended),
        label="old",
        status="active",
        scopes="read",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(customer_suspended),
        label="dead",
        status="revoked",
        scopes="charge",
    )
    report = cross_customer.customer_status_api_keys(conn)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"api_keys": 1, "admin_keys": 1, "never_used": 1},
            "suspended": {"api_keys": 2, "active_keys": 1, "active_permille": 500},
            "closed": {"api_keys": 0},
        },
        api_keys=3,
        hidden=("key_hash",),
    )


def test_notification_channel_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    notification_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "notification",
        customer_id=rid(notification_suspended),
        channel="sms",
        template="dunning",
        status="failed",
    )
    notification_for(conn, network, channel="push", template="reminder", status="queued")
    report = cross_customer.notification_channel_customer_status(conn)
    expect_rows(
        report,
        "channels",
        "channel",
        {
            "email": {"sent": 1, "payload_known": 1, "sent_permille": 1000},
            "sms": {"failed": 1, "suspended_customers": 1, "failure_permille": 1000},
            "push": {"queued": 1},
        },
        notifications=3,
        hidden=("receipt 950",),
    )


def test_customer_credit_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    small = make(conn, "customer", credit_limit_cents=10_000)
    reservation_on(conn, network, day=11, customer=small, status="no_show", hold_fee=300)
    make(conn, "customer", credit_limit_cents=0)
    report = cross_customer.customer_credit_band_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "completed": 1, "hold_fees_cents": 500},
            "50_to_199": {"no_show": 1, "no_show_permille": 1000},
            "zero": {"customers": 1, "reservations": 0},
            "under_50": {"customers": 0},
        },
        reservations=2,
    )


def test_customer_contact_profile_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="sms", template="dunning", status="failed")
    make(conn, "customer", email="quiet-profile@example.com")
    phone_only = make(conn, "customer", phone="+447700900123")
    make(
        conn,
        "notification",
        customer_id=rid(phone_only),
        channel="sms",
        template="reminder",
        status="sent",
    )
    tax_only = make(conn, "customer", tax_id="TAX-PROFILE-9")
    make(
        conn,
        "notification",
        customer_id=rid(tax_only),
        channel="email",
        template="invoice",
        status="queued",
    )
    both = make(conn, "customer", phone="+447700900456", tax_id="TAX-PROFILE-10")
    make(
        conn,
        "notification",
        customer_id=rid(both),
        channel="push",
        template="receipt",
        status="sent",
    )
    make(
        conn,
        "notification",
        customer_id=rid(both),
        channel="sms",
        template="receipt",
        status="sent",
    )
    report = cross_customer.customer_contact_profile_notifications(conn)
    expect_rows(
        report,
        "profiles",
        "contact_profile",
        {
            "email_only": {
                "customers": 2,
                "notifications": 1,
                "sms_messages": 1,
                "failed_message_permille": 1000,
                "messages_per_account_milli": 500,
            },
            "phone_only": {"customers": 1, "sms_share_permille": 1000},
            "tax_only": {"email_messages": 1, "sms_share_permille": 0},
            "phone_and_tax": {"notifications": 2, "push_messages": 1, "sms_share_permille": 500},
        },
        customers=5,
        notifications=5,
        sms_messages=3,
        hidden=("+447700900123", "TAX-PROFILE-9"),
    )


def test_customer_credit_utilisation_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    payment_for(
        conn, network, amount_cents=1200, status="completed", received_at="2026-12-10T09:00:00Z"
    )
    under_half = make(conn, "customer", credit_limit_cents=10_000)
    completed_session(conn, network, day=11, customer=under_half)
    make(
        conn,
        "payment",
        customer_id=rid(under_half),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-12T09:00:00Z",
    )
    make(
        conn,
        "payment",
        customer_id=rid(under_half),
        amount_cents=300,
        method="card",
        status="failed",
        received_at="2026-12-13T09:00:00Z",
    )
    half = make(conn, "customer", credit_limit_cents=1000)
    completed_session(conn, network, day=12, customer=half)
    make(
        conn,
        "payment",
        customer_id=rid(half),
        amount_cents=200,
        method="wallet",
        status="refunded",
        received_at="2026-12-14T09:00:00Z",
    )
    over = make(conn, "customer", credit_limit_cents=900)
    completed_session(conn, network, day=15, customer=over)
    make(
        conn,
        "payment",
        customer_id=rid(over),
        amount_cents=400,
        method="card",
        status="completed",
        received_at="2026-12-16T09:00:00Z",
    )
    no_limit = make(conn, "customer", credit_limit_cents=0)
    make(
        conn,
        "payment",
        customer_id=rid(no_limit),
        amount_cents=700,
        method="cash",
        status="failed",
        received_at="2026-12-17T09:00:00Z",
    )
    report = cross_customer.customer_credit_utilisation_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "utilisation_band",
        {
            "undrawn": {"customers": 1, "completed_cents": 1200, "completed_share_permille": 471},
            "under_half": {
                "payments": 2,
                "failed_payments": 1,
                "payment_completion_permille": 500,
                "completed_payment_milli_cents": 950_000,
            },
            "half_to_limit": {"refunded_payments": 1, "payment_completion_permille": 0},
            "at_or_over_limit": {"completed_cents": 400, "completed_share_permille": 157},
            "no_limit": {"payments": 1, "completed_cents": 0},
        },
        customers=5,
        payments=6,
        completed_cents=2550,
    )


def test_customer_balance_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    mid = make(conn, "customer", email="mid-balance@example.com")
    completed_session(conn, network, day=11, customer=mid, end_meter=121_000_000)
    big = make(conn, "customer", email="big-balance@example.com")
    completed_session(conn, network, day=12, customer=big, end_meter=231_000_000)
    make(conn, "customer", email="settled-balance@example.com")
    report = cross_customer.customer_balance_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "balance_band",
        {
            "settled": {"customers": 1, "sessions": 0},
            "under_10": {
                "sessions": 1,
                "amount_cents": 950,
                "amount_per_customer_milli_cents": 950_000,
                "billed_energy_share_permille": 54,
            },
            "10_to_99": {
                "amount_cents": 5450,
                "energy_mwh": 120_000_000,
                "session_completion_permille": 1000,
            },
            "100_plus": {"amount_cents": 10_400, "billed_energy_share_permille": 622},
        },
        customers=4,
        sessions=3,
        amount_cents=16_800,
    )


def test_customer_joined_cohort_invoices(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=8)
    joined_2025 = make(conn, "customer", joined_on="2025-03-04")
    issued_invoice(conn, network, customer=joined_2025, day=9)
    joined_2026 = make(conn, "customer", joined_on="2026-02-03")
    issued_invoice(conn, network, customer=joined_2026, day=10)
    make(conn, "customer", joined_on="2026-11-20")
    make(conn, "customer", joined_on="2023-05-06")
    future = make(conn, "customer", joined_on="2027-02-01")
    issued_invoice(conn, network, customer=future, day=11)
    report = cross_customer.customer_joined_cohort_invoices(conn, *DEC)
    expect_rows(
        report,
        "eras",
        "joined_era",
        {
            "unknown": {
                "customers": 1,
                "invoices": 1,
                "billed_cents": 950,
                "billed_share_permille": 250,
                "open_cents": 950,
            },
            "joined_pre_2025": {"customers": 1, "invoices": 0},
            "joined_2025": {"issued_invoices": 1, "open_share_of_billed_permille": 1000},
            "joined_2026": {"customers": 2, "invoices": 1, "invoices_per_account_milli": 500},
            "joined_future": {"invoices": 1, "billed_share_permille": 250},
        },
        customers=6,
        invoices=4,
        billed_cents=3800,
        open_cents=3800,
    )


def test_customer_status_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sampled = completed_session(conn, network, day=9)
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-09T10:15:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=40_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-09T10:30:00Z",
        meter_mwh=11_000_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(sampled),
        recorded_at="2026-12-09T10:45:00Z",
        meter_mwh=16_000_000,
        power_kw_milli=80_000,
    )
    unsampled = make(conn, "customer", email="unsampled@example.com")
    completed_session(conn, network, day=10, customer=unsampled)
    make(conn, "customer", status="suspended")
    report = cross_customer.customer_status_meter_readings(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {
                "customers": 2,
                "sessions": 2,
                "meter_samples": 3,
                "powered_samples": 2,
                "peak_power_kw_milli": 80_000,
                "samples_per_session_milli": 1500,
                "powered_sample_permille": 667,
                "sample_span_mwh": 10_000_000,
            },
            "suspended": {"customers": 1, "meter_samples": 0},
            "closed": {"customers": 0, "sessions": 0},
        },
        customers=3,
        sessions=2,
        meter_samples=3,
    )


def test_customer_status_session_connectors(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=8)
    type2 = connector_on(conn, network, label="T2-REACH", standard="type2", max_power_kw=22)
    session_on(conn, network, day=9, end_meter=11_000_000, connector_id=rid(type2))
    neighbour = make(conn, "customer", email="neighbour-reach@example.com")
    completed_session(conn, network, day=10, customer=neighbour)
    make(conn, "customer", status="suspended")
    report = cross_customer.customer_status_session_connectors(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {
                "customers": 2,
                "sessions": 3,
                "connectors_used": 2,
                "standards_used": 2,
                "sites_used": 1,
                "energy_mwh": 50_000_000,
                "connectors_per_customer_milli": 1000,
                "sites_per_session_milli": 333,
                "energy_per_connector_milli_mwh": 25_000_000_000,
            },
            "suspended": {"customers": 1, "sessions": 0, "connectors_used": 0},
            "closed": {"customers": 0},
        },
        customers=3,
        sessions=3,
        energy_mwh=50_000_000,
    )
