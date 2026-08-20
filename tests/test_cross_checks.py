"""Cross-check reports: exposure joined across queues. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    completed_session,
    expect_rows,
    load_event_on,
    make,
    make_campaign,
    nissan_leaf,
    ops_key,
    target_on,
    vehicle_for,
)
from voltline.domain import cross_checks
from voltline.store import Record, rid


def test_campaign_target_charge_point_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtcp_campaign = make_campaign(conn, "Winter rollout")
    target_on(conn, tgtcp_campaign, network["charge_point"], status="updated")
    tgtcp_offline = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="Wallbox",
        max_power_kw=22,
        status="offline",
    )
    target_on(conn, tgtcp_campaign, tgtcp_offline, status="failed")
    tgtcp_faulted = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="ABB",
        max_power_kw=150,
        status="faulted",
    )
    target_on(conn, tgtcp_campaign, tgtcp_faulted, status="pending")
    report = cross_checks.campaign_target_charge_point_status(conn)
    expect_rows(
        report,
        "statuses",
        "charge_point_status",
        {
            "online": {"charge_points": 1, "targets": 1, "updated": 1},
            "offline": {"targets": 1, "failed": 1},
            "faulted": {"targets": 1, "pending": 1},
            "maintenance": {"charge_points": 0},
        },
        targets=3,
    )


def test_load_event_reason_site_country(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T17:30:00Z",
        cap_kw=80,
        reason="emergency",
        status="active",
    )
    loadctry_site = make(
        conn,
        "site",
        city="Berlin",
        country_code="DE",
        timezone="Europe/Berlin",
        status="maintenance",
        grid_capacity_kw=700,
    )
    make(
        conn,
        "load_event",
        site_id=rid(loadctry_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_checks.load_event_reason_site_country(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "peak_shaving": {"events": 1, "duration_minutes": 120},
            "emergency": {"events": 1, "duration_minutes": 30},
            "grid_signal": {"events": 1, "countries": 1, "active_site_events": 0},
            "maintenance": {"events": 0},
        },
        events=3,
        duration_minutes=630,
    )


def test_notification_customer_credit_band(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    notcred_zero = make(conn, "customer", credit_limit_cents=0, email="zero12b@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(notcred_zero),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    make(conn, "customer", credit_limit_cents=10_000, email="mid12b@example.com")
    report = cross_checks.notification_customer_credit_band(conn)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "notifications": 1, "sent": 1},
            "zero": {"customers": 1, "notifications": 1, "failed": 1},
            "50_to_199": {"customers": 1, "notifications": 0},
        },
        notifications=2,
        hidden=("balance due",),
    )


def test_api_key_customer_balance_band(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    keybal_owing = make(conn, "customer", email="owing12@example.com")
    completed_session(conn, network, day=11, customer=keybal_owing)
    make(
        conn,
        "api_key",
        customer_id=rid(keybal_owing),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    make(conn, "customer", email="quiet12@example.com")
    report = cross_checks.api_key_customer_balance_band(conn)
    expect_rows(
        report,
        "bands",
        "balance_band",
        {
            "settled": {"customers": 2, "keys": 1, "admin_keys": 1},
            "under_10": {"customers": 1, "keys": 1, "write_keys": 1},
            "100_plus": {"customers": 0},
        },
        keys=2,
        hidden=("key_hash",),
    )


def test_vehicle_customer_credit_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    tesla: Record,
) -> None:
    vehicle_for(
        conn,
        network,
        make="VW",
        model="ID.4",
        battery_capacity_kwh=55,
        max_charge_kw=110,
        connector_standard="ccs",
    )
    vehcred_zero = make(conn, "customer", credit_limit_cents=0, email="zeroveh@example.com")
    nissan_leaf(conn, vehcred_zero)
    make(conn, "customer", credit_limit_cents=10_000, email="midveh@example.com")
    report = cross_checks.vehicle_customer_credit_band(conn)
    expect_rows(
        report,
        "bands",
        "credit_band",
        {
            "200_plus": {"customers": 1, "vehicles": 2, "battery_kwh_total": 137},
            "zero": {"customers": 1, "vehicles": 1, "battery_kwh_total": 30},
            "50_to_199": {"customers": 1, "vehicles": 0},
        },
        vehicles=3,
        customers=3,
    )
