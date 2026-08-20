"""Split reports in splits_people_b over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make, make_many, rid
from voltline.domain import splits_people_b
from voltline.store import Record


def test_vcs25_connector_standard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "vehicle",
        {"connector_standard": "ccs", "battery_capacity_kwh": 125},
        {"connector_standard": "chademo", "battery_capacity_kwh": 160},
        {"connector_standard": "chademo", "battery_capacity_kwh": 315},
        customer_id=rid(network["customer"]),
    )
    report = splits_people_b.vehicle_connector_standard_split(conn)
    expect_rows(
        report,
        "vehicle_connector_standard_rows",
        "connector_standard",
        {
            "ccs": {"records": 1, "distinct_customers": 1, "total_battery_capacity_kwh": 125},
            "chademo": {"records": 2, "distinct_customers": 1, "total_battery_capacity_kwh": 475},
        },
        records=3,
        total_battery_capacity_kwh=600,
        count=6,
        zero="type2",
    )


def test_vm11_make(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "vehicle",
        {"make": "Tesla", "battery_capacity_kwh": 82},
        {"make": "Tesla", "battery_capacity_kwh": 104},
        {"make": "Nissan", "battery_capacity_kwh": 206},
        customer_id=rid(network["customer"]),
    )
    report = splits_people_b.vehicle_make_split(conn)
    expect_rows(
        report,
        "vehicle_make_rows",
        "make",
        {
            "Tesla": {"records": 2, "distinct_customers": 1, "total_battery_capacity_kwh": 186},
            "Nissan": {"records": 1, "distinct_customers": 1, "total_battery_capacity_kwh": 206},
        },
        records=3,
        total_battery_capacity_kwh=392,
    )


def test_vbckb32_battery_capacity_kwh_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "vehicle",
        {"battery_capacity_kwh": 58},
        {"battery_capacity_kwh": 132},
        {"battery_capacity_kwh": 140},
        customer_id=rid(network["customer"]),
    )
    report = splits_people_b.vehicle_battery_capacity_kwh_band_split(conn)
    expect_rows(
        report,
        "vehicle_battery_capacity_kwh_band_rows",
        "battery_capacity_kwh_band",
        {
            "under_60kwh": {
                "records": 1,
                "distinct_customers": 1,
                "total_battery_capacity_kwh": 58,
            },
            "85_plus_kwh": {
                "records": 2,
                "distinct_customers": 1,
                "total_battery_capacity_kwh": 272,
            },
        },
        records=3,
        total_battery_capacity_kwh=330,
        count=3,
        zero="60_to_84kwh",
    )


def test_vmckb25_max_charge_kw_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "vehicle",
        {"max_charge_kw": 82, "battery_capacity_kwh": 166},
        {"max_charge_kw": 88, "battery_capacity_kwh": 212},
        {"max_charge_kw": 330, "battery_capacity_kwh": 418},
        customer_id=rid(network["customer"]),
    )
    report = splits_people_b.vehicle_max_charge_kw_band_split(conn)
    expect_rows(
        report,
        "vehicle_max_charge_kw_band_rows",
        "max_charge_kw_band",
        {
            "under_100kw": {
                "records": 2,
                "distinct_customers": 1,
                "total_battery_capacity_kwh": 378,
            },
            "200_plus_kw": {
                "records": 1,
                "distinct_customers": 1,
                "total_battery_capacity_kwh": 418,
            },
        },
        records=3,
        total_battery_capacity_kwh=796,
        count=3,
        zero="100_to_199kw",
    )


def test_vcs22_customer_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vcs22_cust_b = make(conn, "customer", status="suspended")
    make_many(
        conn,
        "vehicle",
        {"battery_capacity_kwh": 202, "customer_id": rid(network["customer"])},
        {"battery_capacity_kwh": 254, "customer_id": rid(network["customer"])},
        {"battery_capacity_kwh": 506, "customer_id": rid(vcs22_cust_b)},
    )
    report = splits_people_b.vehicle_customer_status_split(conn)
    expect_rows(
        report,
        "vehicle_customer_status_rows",
        "customer_status",
        {
            "active": {"records": 2, "distinct_customers": 1, "total_battery_capacity_kwh": 456},
            "suspended": {"records": 1, "distinct_customers": 1, "total_battery_capacity_kwh": 506},
        },
        records=3,
        total_battery_capacity_kwh=962,
        count=3,
        zero="closed",
    )


def test_ns18_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "notification",
        {"status": "queued", "payload_summary": "ns18 payload 1"},
        {"status": "sent", "payload_summary": "ns18 payload 2"},
        {"status": "sent", "payload_summary": "ns18 payload 3"},
        customer_id=rid(network["customer"]),
        channel="email",
        template="receipt",
    )
    report = splits_people_b.notification_status_split(conn)
    expect_rows(
        report,
        "notification_status_rows",
        "status",
        {
            "queued": {"records": 1, "distinct_customers": 1},
            "sent": {"records": 2, "distinct_customers": 1},
        },
        records=3,
        count=3,
        zero="failed",
    )
