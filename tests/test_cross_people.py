"""Cross-people reports: customer and vehicle attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    api_key_for,
    at,
    completed_session,
    expect_rows,
    make,
    ops_key,
    start_session,
    vehicle_for,
)
from voltline.domain import charging, cross_people, support_ops
from voltline.store import Record, rid


def test_vehicle_model_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    modss_car = vehicle_for(conn, network, make="Tesla", model="Model 3", connector_standard="ccs")
    modss_session = start_session(conn, network, vehicle_id=rid(modss_car), started_at=at(15, 10))
    charging.stop_session(
        conn, rid(modss_session), actor=ACTOR, end_meter_mwh=11_000_000, ended_at=at(15, 11)
    )
    report = cross_people.vehicle_model_sessions(conn, *DEC)
    expect_rows(
        report,
        "models",
        "model",
        {
            "no_vehicle": {"sessions": 1, "vehicles": 0},
            "Model 3": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500, "vehicles": 1},
        },
        sessions=2,
        amount_cents=1450,
    )


def test_customer_email_domain_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    edom_ada = make(conn, "customer", email="ada@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(edom_ada),
        channel="email",
        template="receipt",
        status="sent",
        payload_summary="receipt 950",
    )
    make(
        conn,
        "notification",
        customer_id=rid(edom_ada),
        channel="push",
        template="receipt",
        status="queued",
        payload_summary="receipt 950",
    )
    edom_bob = make(conn, "customer", email="bob@fleet.io")
    make(
        conn,
        "notification",
        customer_id=rid(edom_bob),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    report = cross_people.customer_email_domain_notifications(conn)
    expect_rows(
        report,
        "domains",
        "email_domain",
        {
            "example.com": {
                "notifications": 2,
                "sent": 1,
                "queued": 1,
                "customers": 1,
                "channels": 2,
            },
            "fleet.io": {"notifications": 1, "failed": 1, "failure_permille": 1000},
        },
        notifications=3,
        hidden=("ada@example.com", "receipt 950"),
    )


def test_api_key_expiry_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    api_key_for(
        conn,
        network,
        label="old sync",
        scopes="read",
        status="active",
        expires_at="2026-12-01T00:00:00Z",
    )
    ops_key(conn, network, expires_at="2027-02-01T00:00:00Z")
    api_key_for(conn, network, label="fleet writer", scopes="read,write", status="revoked")
    keyexp_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "api_key",
        customer_id=rid(keyexp_suspended),
        label="long lived",
        scopes="read",
        status="active",
        expires_at="2028-01-01T00:00:00Z",
    )
    report = cross_people.api_key_expiry_band_customers(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "expiry_band",
        {
            "expired_by_date": {"keys": 1, "active": 1},
            "within_90_days": {"keys": 1, "admin_keys": 1},
            "no_expiry": {"keys": 1, "revoked": 1},
            "later": {"keys": 1, "suspended_customers": 1},
        },
        keys=4,
        admin_keys=1,
        hidden=("key_hash",),
    )


def test_vehicle_charge_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec13_session: Record,
) -> None:
    vehchg_slow = vehicle_for(conn, network, max_charge_kw=40, connector_standard="ccs")
    vehchg_slow_session = start_session(
        conn, network, vehicle_id=rid(vehchg_slow), started_at=at(16, 10)
    )
    charging.stop_session(
        conn, rid(vehchg_slow_session), actor=ACTOR, end_meter_mwh=11_000_000, ended_at=at(16, 11)
    )
    vehchg_fast = vehicle_for(conn, network, max_charge_kw=200, connector_standard="ccs")
    vehchg_fast_session = start_session(
        conn, network, vehicle_id=rid(vehchg_fast), started_at=at(17, 10)
    )
    charging.stop_session(
        conn, rid(vehchg_fast_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(17, 11)
    )
    report = cross_people.vehicle_charge_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "charge_band",
        {
            "no_vehicle": {"sessions": 1},
            "under_50kw": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
            "150_plus_kw": {"sessions": 1, "energy_mwh": 20000000, "amount_cents": 950},
            "50_to_149kw": {"sessions": 0},
        },
        sessions=3,
        amount_cents=2400,
    )


def test_customer_joined_weekday_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec14_session: Record,
) -> None:
    joinwd_monday = make(conn, "customer", joined_on="2026-12-07")
    completed_session(conn, network, day=18, customer=joinwd_monday)
    make(conn, "customer", joined_on="2026-12-12")
    report = cross_people.customer_joined_weekday_sessions(conn, *DEC)
    expect_rows(
        report,
        "weekdays",
        "joined_weekday",
        {
            "unknown": {"customers": 1, "sessions": 1},
            "monday": {
                "customers": 1,
                "sessions": 1,
                "amount_cents": 950,
                "sessions_per_customer_milli": 1000,
            },
            "saturday": {"customers": 1, "sessions": 0},
            "friday": {"customers": 0},
        },
        sessions=2,
        customers=3,
    )


def test_customer_credit_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    crednot_zero = make(conn, "customer", credit_limit_cents=0)
    make(
        conn,
        "notification",
        customer_id=rid(crednot_zero),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    make(conn, "customer", credit_limit_cents=10_000)
    report = cross_people.customer_credit_band_notifications(conn)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "notifications": 1, "sent": 1},
            "zero": {"customers": 1, "notifications": 1, "failed": 1, "failure_permille": 1000},
            "50_to_199": {"customers": 1, "notifications": 0},
            "under_50": {"customers": 0},
        },
        notifications=2,
        hidden=("balance due",),
    )


def test_customer_active_api_key_privilege_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    keypriv_writer = make(conn, "customer")
    make(
        conn,
        "api_key",
        customer_id=rid(keypriv_writer),
        label="writer",
        scopes="read,write",
        status="active",
    )
    completed_session(conn, network, day=18, customer=keypriv_writer)
    keypriv_admin = make(conn, "customer")
    make(
        conn,
        "api_key",
        customer_id=rid(keypriv_admin),
        label="admin",
        scopes="read,admin",
        status="active",
    )
    keypriv_reader = make(conn, "customer")
    make(
        conn,
        "api_key",
        customer_id=rid(keypriv_reader),
        label="reader",
        scopes="read",
        status="active",
    )
    keypriv_revoked = make(conn, "customer")
    make(
        conn,
        "api_key",
        customer_id=rid(keypriv_revoked),
        label="old admin",
        scopes="admin",
        status="revoked",
    )
    completed_session(conn, network, day=19, customer=keypriv_revoked)
    report = cross_people.customer_active_api_key_privilege_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "key_privilege",
        {
            "no_active_key": {
                "customers": 2,
                "active_customers": 2,
                "sessions": 2,
                "amount_cents": 1900,
                "sessions_per_customer_milli": 1000,
            },
            "write": {"customers": 1, "sessions": 1, "amount_cents": 950},
            "admin": {"customers": 1, "sessions": 0, "active_customer_permille": 0},
            "read_only": {"customers": 1, "sessions": 0},
        },
        customers=5,
        sessions=3,
        amount_cents=2850,
        hidden=("old admin",),
    )


def test_customer_email_domain_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    domsess_fleet = make(conn, "customer", email="ops@fleet.io")
    completed_session(conn, network, day=18, customer=domsess_fleet)
    domsess_second = make(conn, "customer", email="sam@example.com")
    completed_session(conn, network, day=19, customer=domsess_second)
    report = cross_people.customer_email_domain_sessions(conn, *DEC)
    expect_rows(
        report,
        "domains",
        "email_domain",
        {
            "example.com": {
                "sessions": 2,
                "customers": 2,
                "amount_cents": 1900,
                "session_share_permille": 667,
            },
            "fleet.io": {"sessions": 1, "customers": 1, "amount_cents": 950},
        },
        sessions=3,
        amount_cents=2850,
        hidden=("ops@fleet.io", "sam@example.com"),
    )


def test_api_key_last_used_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(
        conn,
        "api_key",
        customer_id=rid(network["customer"]),
        label="never used",
        scopes="read",
        status="revoked",
    )
    lastuse_stale = api_key_for(
        conn, network, label="stale admin", scopes="read,admin", status="active"
    )
    lastuse_recent = api_key_for(
        conn,
        network,
        label="recent",
        scopes="read",
        status="active",
        expires_at="2027-06-01T00:00:00Z",
    )
    lastuse_edge = api_key_for(conn, network, label="ninety days", scopes="read", status="active")
    lastuse_suspended = make(conn, "customer", status="suspended")
    lastuse_future = make(
        conn,
        "api_key",
        customer_id=rid(lastuse_suspended),
        label="future",
        scopes="read",
        status="active",
    )
    # last_used_at is protected and no domain writer stamps it yet,
    # so the recency states are seeded directly with bound values.
    for key, stamp in (
        (lastuse_stale, "2026-08-01T00:00:00Z"),
        (lastuse_recent, "2026-12-15T00:00:00Z"),
        (lastuse_edge, "2026-09-21T00:00:00Z"),
        (lastuse_future, "2027-01-05T00:00:00Z"),
    ):
        conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (stamp, rid(key)))
    report = cross_people.api_key_last_used_band_customers(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "last_used_band",
        {
            "never_used": {"keys": 1, "revoked": 1, "active": 0},
            "stale_90_plus": {"keys": 1, "active": 1, "admin_keys": 1, "admin_permille": 1000},
            "used_within_90": {"keys": 2, "active": 2, "no_expiry_keys": 1},
            "future_dated": {"keys": 1, "suspended_customers": 1},
        },
        keys=5,
        active=4,
        admin_keys=1,
        hidden=("key_hash", "stale admin"),
    )


def test_customer_phone_presence_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(
        conn,
        "reservation",
        customer_id=rid(network["customer"]),
        connector_id=rid(network["connector"]),
        starts_at="2026-12-10T10:00:00Z",
        ends_at="2026-12-10T12:00:00Z",
        status="completed",
        hold_fee_cents=300,
    )
    phonepres_driver = make(conn, "customer", phone="+44 20 7946 0000")
    make(
        conn,
        "reservation",
        customer_id=rid(phonepres_driver),
        connector_id=rid(network["connector"]),
        starts_at="2026-12-11T10:00:00Z",
        ends_at="2026-12-11T12:00:00Z",
        status="no_show",
        hold_fee_cents=200,
    )
    make(
        conn,
        "reservation",
        customer_id=rid(phonepres_driver),
        connector_id=rid(network["connector"]),
        starts_at="2026-12-12T10:00:00Z",
        ends_at="2026-12-12T12:00:00Z",
        status="booked",
        hold_fee_cents=100,
    )
    make(conn, "customer", phone="+44 20 7946 0001")
    report = cross_people.customer_phone_presence_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "phone_presence",
        {
            "has_phone": {
                "customers": 2,
                "reservations": 2,
                "no_show": 1,
                "open_reservations": 1,
                "hold_fee_cents": 300,
                "no_show_permille": 500,
                "completion_permille": 0,
            },
            "no_phone": {
                "customers": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fee_cents": 300,
                "completion_permille": 1000,
            },
        },
        customers=3,
        reservations=3,
        completed=1,
        no_show=1,
        hold_fee_cents=600,
        hidden=("+44 20 7946 0000",),
    )


def test_customer_credit_band_support_tickets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    credsup_urgent = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="cannot_charge",
        priority="critical",
        subject="Urgent plug failure",
        opened_at=at(10, 9),
        customer_id=rid(network["customer"]),
    )
    support_ops.assign_ticket(conn, rid(credsup_urgent), actor=ACTOR, assignee="sam")
    credsup_zero = make(conn, "customer", credit_limit_cents=0)
    credsup_card = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="payment",
        subject="Card declined",
        opened_at=at(10, 9),
        customer_id=rid(credsup_zero),
    )
    support_ops.transition_ticket(conn, rid(credsup_card), actor=ACTOR, target="triaged")
    support_ops.resolve_ticket(
        conn, rid(credsup_card), actor=ACTOR, resolution="Card retried", at=at(10, 12)
    )
    credsup_balance = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="account",
        priority="high",
        subject="Balance question",
        opened_at=at(10, 9),
        customer_id=rid(credsup_zero),
    )
    support_ops.assign_ticket(conn, rid(credsup_balance), actor=ACTOR, assignee="lee")
    for credsup_target in ("triaged", "in_progress", "waiting_customer"):
        support_ops.transition_ticket(
            conn, rid(credsup_balance), actor=ACTOR, target=credsup_target
        )
    make(conn, "customer", credit_limit_cents=10_000)
    report = cross_people.customer_credit_band_support_tickets(conn)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {
                "customers": 1,
                "tickets": 1,
                "open_tickets": 1,
                "critical_or_high": 1,
                "critical_or_high_permille": 1000,
            },
            "zero": {
                "customers": 1,
                "customers_with_tickets": 1,
                "tickets": 2,
                "open_tickets": 1,
                "resolved_or_closed": 1,
                "open_permille": 500,
                "affected_customer_permille": 1000,
            },
            "50_to_199": {"customers": 1, "tickets": 0},
            "under_50": {"customers": 0},
        },
        customers=3,
        tickets=3,
        open_tickets=2,
        critical_or_high=2,
        hidden=("Urgent plug failure", "Card declined"),
    )


def test_customer_joined_tenure_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(
        conn,
        "payment",
        customer_id=rid(network["customer"]),
        amount_cents=950,
        method="card",
        status="completed",
        received_at="2026-12-10T10:00:00Z",
    )
    tenure_new = make(conn, "customer", joined_on="2026-12-01")
    make(
        conn,
        "payment",
        customer_id=rid(tenure_new),
        amount_cents=500,
        method="card",
        status="failed",
        received_at="2026-12-05T10:00:00Z",
    )
    make(
        conn,
        "payment",
        customer_id=rid(tenure_new),
        amount_cents=700,
        method="wallet",
        status="completed",
        received_at="2026-12-06T10:00:00Z",
    )
    make(conn, "customer", joined_on="2026-06-01")
    make(conn, "customer", joined_on="2026-09-21")
    tenure_old = make(conn, "customer", joined_on="2025-01-01")
    make(
        conn,
        "payment",
        customer_id=rid(tenure_old),
        amount_cents=2000,
        method="bank_transfer",
        status="completed",
        received_at="2026-12-01T10:00:00Z",
    )
    make(
        conn,
        "payment",
        customer_id=rid(tenure_old),
        amount_cents=9999,
        method="card",
        status="completed",
        received_at="2027-01-01T10:00:00Z",
    )
    make(conn, "customer", joined_on="2027-02-01")
    report = cross_people.customer_joined_tenure_band_payments(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "tenure_band",
        {
            "unknown": {
                "customers": 1,
                "payments": 1,
                "completed_payments": 1,
                "completed_amount_cents": 950,
            },
            "under_90_days": {
                "customers": 1,
                "payments": 2,
                "failed_payments": 1,
                "completed_amount_cents": 700,
                "completed_permille": 500,
                "methods": 2,
            },
            "90_to_364_days": {"customers": 2, "payments": 0},
            "365_plus_days": {
                "customers": 1,
                "payments": 1,
                "completed_amount_cents": 2000,
                "paying_customer_permille": 1000,
            },
            "future_joined": {"customers": 1, "payments": 0},
        },
        customers=6,
        payments=4,
        completed_payments=3,
        completed_amount_cents=3650,
    )
