"""Cross-fleet reports: vehicles and customers joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    expect_rows,
    make,
    nissan_leaf,
    reservation_on,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_fleet, support_ops
from voltline.store import Record, rid


def test_customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    vehcnt_fleet = make(conn, "customer", email="fleet@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(vehcnt_fleet),
        make="Ford",
        model="Transit",
        connector_standard="ccs",
    )
    make(
        conn,
        "vehicle",
        customer_id=rid(vehcnt_fleet),
        make="Ford",
        model="E-Transit",
        connector_standard="ccs",
    )
    completed_session(conn, network, day=12, customer=vehcnt_fleet)
    vehcnt_single = make(conn, "customer", email="single@example.com")
    nissan_leaf(conn, vehcnt_single)
    report = cross_fleet.customer_vehicle_count_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "vehicle_count_band",
        {
            "no_vehicle": {"customers": 1, "sessions": 1},
            "multi_vehicle": {"customers": 1, "sessions": 1, "amount_cents": 950},
            "one_vehicle": {"customers": 1, "sessions": 0},
        },
        customers=3,
        sessions=2,
    )


def test_vehicle_standard_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    vehstd_ccs_car = vehicle_for(
        conn, network, make="Tesla", model="Model Y", connector_standard="ccs"
    )
    session_on(conn, network, day=14, end_meter=21_000_000, vehicle_id=rid(vehstd_ccs_car))
    vehstd_plug = type2_plug(conn, network)
    vehstd_t2_car = vehicle_for(
        conn, network, make="Renault", model="Zoe", connector_standard="type2"
    )
    session_on(conn, network, day=15, connector_id=rid(vehstd_plug), vehicle_id=rid(vehstd_t2_car))
    report = cross_fleet.vehicle_standard_sessions(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "vehicle_standard",
        {
            "no_vehicle": {"sessions": 1, "vehicles": 0},
            "ccs": {"sessions": 1, "amount_cents": 950},
            "type2": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
        },
        sessions=3,
        amount_cents=2400,
    )


def test_customer_status_reservations(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    completed_booking: Record,
) -> None:
    custres_suspended = make(conn, "customer", status="suspended", email="held@example.com")
    reservation_on(conn, network, day=12, customer=custres_suspended, hold_fee=400)
    report = cross_fleet.customer_status_reservations(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"customers": 1, "reservations": 1, "completed": 1},
            "suspended": {"customers": 1, "reservations": 1, "booked": 1, "hold_fees_cents": 400},
            "closed": {"customers": 0},
        },
        reservations=2,
    )


def test_customer_balance_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    balnot_owing = make(conn, "customer", email="owing@example.com")
    completed_session(conn, network, day=11, customer=balnot_owing)
    make(
        conn,
        "notification",
        customer_id=rid(balnot_owing),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    make(conn, "customer", email="quiet@example.com")
    report = cross_fleet.customer_balance_band_notifications(conn)
    expect_rows(
        report,
        "bands",
        "balance_band",
        {
            "settled": {"customers": 2, "notifications": 1, "sent": 1},
            "under_10": {"customers": 1, "notifications": 1, "failed": 1, "failure_permille": 1000},
            "100_plus": {"customers": 0},
        },
        notifications=2,
        hidden=("balance due",),
    )


def test_vehicle_battery_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], tesla: Record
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
    battcust_suspended = make(conn, "customer", status="suspended", email="parked@example.com")
    nissan_leaf(conn, battcust_suspended)
    report = cross_fleet.vehicle_battery_band_customers(conn)
    expect_rows(
        report,
        "bands",
        "battery_band",
        {
            "70_plus_kwh": {"vehicles": 1, "battery_kwh_total": 82, "active_customers": 1},
            "40_to_69kwh": {"vehicles": 1, "average_battery_milli_kwh": 55000},
            "under_40kwh": {"vehicles": 1, "suspended_customers": 1},
        },
        vehicles=3,
        battery_kwh_total=167,
    )


def test_customer_joined_year_notifications(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    joinyr_old = make(conn, "customer", joined_on="2025-06-01", email="old@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(joinyr_old),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    make(conn, "customer", joined_on="2026-01-15", email="new@example.com")
    report = cross_fleet.customer_joined_year_notifications(conn)
    expect_rows(
        report,
        "years",
        "joined_year",
        {
            "unknown": {"customers": 1, "notifications": 1, "sent": 1},
            "2025": {"customers": 1, "notifications": 1, "failed": 1},
            "2026": {"customers": 1, "notifications": 0},
        },
        customers=3,
        notifications=2,
    )


def test_customer_vehicle_count_band_reservations(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    completed_booking: Record,
) -> None:
    rescnt_fleet = make(conn, "customer", email="resfleet@example.com")
    make(conn, "vehicle", customer_id=rid(rescnt_fleet), make="Ford", model="Transit")
    make(conn, "vehicle", customer_id=rid(rescnt_fleet), make="Ford", model="E-Transit")
    reservation_on(conn, network, day=12, customer=rescnt_fleet, hold_fee=400)
    reservation_on(conn, network, day=13, customer=rescnt_fleet, status="no_show", hold_fee=100)
    rescnt_single = make(conn, "customer", email="ressingle@example.com")
    nissan_leaf(conn, rescnt_single)
    report = cross_fleet.customer_vehicle_count_band_reservations(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "vehicle_count_band",
        {
            "no_vehicle": {
                "customers": 1,
                "reservations": 1,
                "completed": 1,
                "hold_fees_cents": 500,
            },
            "multi_vehicle": {
                "customers": 1,
                "reservations": 2,
                "booked": 1,
                "no_show": 1,
                "no_show_permille": 500,
                "hold_fees_cents": 500,
            },
            "one_vehicle": {"customers": 1, "reservations": 0},
        },
        customers=3,
        reservations=3,
        hold_fees_cents=1000,
    )


def test_customer_standard_mix_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    mix_multi = make(conn, "customer", email="mixmulti@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(mix_multi),
        make="Tesla",
        model="Model 3",
        connector_standard="ccs",
    )
    make(
        conn,
        "vehicle",
        customer_id=rid(mix_multi),
        make="Renault",
        model="Zoe",
        connector_standard="type2",
    )
    completed_session(conn, network, day=12, customer=mix_multi)
    mix_single = make(conn, "customer", email="mixsingle@example.com")
    nissan_leaf(conn, mix_single)
    completed_session(conn, network, day=13, customer=mix_single)
    report = cross_fleet.customer_standard_mix_sessions(conn, *DEC)
    expect_rows(
        report,
        "mixes",
        "standard_mix",
        {
            "no_vehicle": {"sessions": 1, "customers": 1, "vehicles": 0},
            "multi_standard": {
                "sessions": 1,
                "customers": 1,
                "amount_cents": 950,
                "session_share_permille": 333,
            },
            "single_standard": {"sessions": 1, "customers": 1, "energy_mwh": 20000000},
            "no_customer": {"sessions": 0, "customers": 0},
        },
        sessions=3,
        customers=3,
        amount_cents=2850,
    )


def test_vehicle_charge_rate_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    crate_fast = vehicle_for(
        conn, network, make="Tesla", model="Model 3", battery_capacity_kwh=82, max_charge_kw=170
    )
    session_on(conn, network, day=14, vehicle_id=rid(crate_fast))
    crate_slow = vehicle_for(
        conn, network, make="VW", model="e-Up", battery_capacity_kwh=75, max_charge_kw=50
    )
    session_on(conn, network, day=15, vehicle_id=rid(crate_slow))
    crate_mid = vehicle_for(
        conn, network, make="Hyundai", model="Kona", battery_capacity_kwh=50, max_charge_kw=75
    )
    session_on(conn, network, day=16, vehicle_id=rid(crate_mid))
    crate_unknown = vehicle_for(
        conn, network, make="Kit", model="Special", battery_capacity_kwh=None, max_charge_kw=None
    )
    session_on(conn, network, day=17, vehicle_id=rid(crate_unknown))
    report = cross_fleet.vehicle_charge_rate_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "charge_rate_band",
        {
            "no_vehicle": {"sessions": 1, "vehicles": 0, "amount_cents": 950},
            "2_plus_c": {
                "sessions": 1,
                "vehicles": 1,
                "average_battery_milli_kwh": 82000,
                "session_max_charge_kw_total": 170,
            },
            "under_1c": {"sessions": 1, "amount_cents": 500, "session_battery_kwh_total": 75},
            "1_to_under_2c": {"sessions": 1, "session_max_charge_kw_total": 75},
            "unknown_spec": {"sessions": 1, "session_battery_kwh_total": 0},
        },
        sessions=5,
        amount_cents=2950,
    )


def test_customer_largest_battery_band_payments(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "payment", customer_id=rid(network["customer"]))
    bigpay_owner = make(conn, "customer", email="bigpay@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(bigpay_owner),
        make="Tesla",
        model="Model 3",
        battery_capacity_kwh=82,
        max_charge_kw=170,
    )
    make(conn, "payment", customer_id=rid(bigpay_owner), amount_cents=2000)
    make(
        conn,
        "payment",
        customer_id=rid(bigpay_owner),
        amount_cents=500,
        status="failed",
        method="wallet",
    )
    smallpay_owner = make(conn, "customer", email="smallpay@example.com")
    nissan_leaf(conn, smallpay_owner)
    make(conn, "payment", customer_id=rid(smallpay_owner), amount_cents=300, status="refunded")
    midpay_owner = make(conn, "customer", email="midpay@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(midpay_owner),
        make="VW",
        model="ID.4",
        battery_capacity_kwh=55,
        max_charge_kw=110,
    )
    report = cross_fleet.customer_largest_battery_band_payments(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "largest_battery_band",
        {
            "no_vehicle": {"customers": 1, "payments": 1, "completed_cents": 950},
            "70_plus_kwh": {
                "customers": 1,
                "payments": 2,
                "completed": 1,
                "failed": 1,
                "failure_permille": 500,
                "completed_cents": 2000,
                "methods": 2,
            },
            "under_40kwh": {"customers": 1, "payments": 1, "refunded": 1, "completed_cents": 0},
            "40_to_69kwh": {"customers": 1, "payments": 0},
            "unknown_battery": {"customers": 0},
        },
        customers=4,
        payments=4,
        completed_cents=2950,
    )


def test_customer_joined_year_vehicles(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    joinveh_old = make(conn, "customer", joined_on="2025-06-01", email="joinveh-old@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(joinveh_old),
        make="Tesla",
        model="Model 3",
        battery_capacity_kwh=82,
        max_charge_kw=170,
        connector_standard="ccs",
    )
    make(
        conn,
        "vehicle",
        customer_id=rid(joinveh_old),
        make="Renault",
        model="Zoe",
        battery_capacity_kwh=55,
        max_charge_kw=110,
        connector_standard="type2",
    )
    joinveh_new = make(
        conn,
        "customer",
        joined_on="2026-01-15",
        status="suspended",
        email="joinveh-new@example.com",
    )
    nissan_leaf(conn, joinveh_new)
    report = cross_fleet.customer_joined_year_vehicles(conn)
    expect_rows(
        report,
        "years",
        "joined_year",
        {
            "unknown": {"customers": 1, "vehicles": 0, "active_customers": 1},
            "2025": {
                "customers": 1,
                "vehicles": 2,
                "battery_kwh_total": 137,
                "standards": 2,
                "vehicles_per_customer_milli": 2000,
            },
            "2026": {
                "customers": 1,
                "vehicles": 1,
                "suspended_customers": 1,
                "battery_kwh_total": 30,
            },
        },
        customers=3,
        vehicles=3,
        battery_kwh_total=167,
    )


def test_customer_fastest_vehicle_band_support_tickets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    opened = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="cannot_charge",
        subject="Connector will not start",
        opened_at=opened,
        customer_id=rid(network["customer"]),
    )
    fastsup_owner = make(conn, "customer", email="fastsup@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(fastsup_owner),
        make="Tesla",
        model="Model 3",
        battery_capacity_kwh=82,
        max_charge_kw=170,
    )
    fastsup_derated = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="cannot_charge",
        subject="Derated at 40 percent",
        opened_at=opened,
        priority="critical",
        customer_id=rid(fastsup_owner),
    )
    support_ops.transition_ticket(conn, rid(fastsup_derated), actor=ACTOR, target="triaged")
    support_ops.transition_ticket(conn, rid(fastsup_derated), actor=ACTOR, target="in_progress")
    fastsup_receipt = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="payment",
        subject="Receipt query",
        opened_at=opened,
        customer_id=rid(fastsup_owner),
    )
    support_ops.transition_ticket(conn, rid(fastsup_receipt), actor=ACTOR, target="triaged")
    support_ops.resolve_ticket(
        conn,
        rid(fastsup_receipt),
        actor=ACTOR,
        resolution="Receipt resent",
        at=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
    )
    slowsup_owner = make(conn, "customer", email="slowsup@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(slowsup_owner),
        make="VW",
        model="e-Up",
        battery_capacity_kwh=40,
        max_charge_kw=40,
    )
    slowsup_locked = support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category="account",
        subject="Locked out",
        opened_at=opened,
        priority="high",
        customer_id=rid(slowsup_owner),
    )
    support_ops.transition_ticket(conn, rid(slowsup_locked), actor=ACTOR, target="triaged")
    support_ops.transition_ticket(conn, rid(slowsup_locked), actor=ACTOR, target="in_progress")
    support_ops.transition_ticket(conn, rid(slowsup_locked), actor=ACTOR, target="waiting_customer")
    midsup_owner = make(conn, "customer", email="midsup@example.com")
    make(
        conn,
        "vehicle",
        customer_id=rid(midsup_owner),
        make="VW",
        model="ID.4",
        battery_capacity_kwh=55,
        max_charge_kw=110,
    )
    report = cross_fleet.customer_fastest_vehicle_band_support_tickets(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "fastest_vehicle_band",
        {
            "no_vehicle": {"customers": 1, "tickets": 1, "unresolved": 1, "cannot_charge": 1},
            "150_plus_kw": {
                "customers": 1,
                "tickets": 2,
                "unresolved": 1,
                "resolved_or_closed": 1,
                "critical": 1,
                "cannot_charge_permille": 500,
                "categories": 2,
            },
            "under_50kw": {"customers": 1, "tickets": 1, "high": 1, "unresolved": 1},
            "50_to_149kw": {"customers": 1, "tickets": 0},
            "unknown_charge_rate": {"customers": 0},
        },
        customers=4,
        tickets=4,
        unresolved=3,
    )
