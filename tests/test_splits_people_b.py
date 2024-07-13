"""Split reports in splits_people_b over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make, rid
from voltline.domain import splits_people_b
from voltline.store import Record


def test_vcs25_connector_standard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", connector_standard='ccs', battery_capacity_kwh=125,
        customer_id=rid(network['customer']))
    make(conn, "vehicle", connector_standard='chademo', battery_capacity_kwh=160,
        customer_id=rid(network['customer']))
    make(conn, "vehicle", connector_standard='chademo', battery_capacity_kwh=315,
        customer_id=rid(network['customer']))
    report = splits_people_b.vehicle_connector_standard_split(conn)
    expect_rows(report, "vehicle_connector_standard_rows", "connector_standard",
        {
        'ccs': {'records': 1, 'distinct_customers': 1, 'total_battery_capacity_kwh': 125},
        'chademo': {'records': 2, 'distinct_customers': 1, 'total_battery_capacity_kwh': 475}},
        records=3, total_battery_capacity_kwh=600, count=6, zero='type2')

def test_vm11_make(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", make='Tesla', battery_capacity_kwh=82,
        customer_id=rid(network['customer']))
    make(conn, "vehicle", make='Tesla', battery_capacity_kwh=104,
        customer_id=rid(network['customer']))
    make(conn, "vehicle", make='Nissan', battery_capacity_kwh=206,
        customer_id=rid(network['customer']))
    report = splits_people_b.vehicle_make_split(conn)
    expect_rows(report, "vehicle_make_rows", "make",
        {
        'Tesla': {'records': 2, 'distinct_customers': 1, 'total_battery_capacity_kwh': 186},
        'Nissan': {'records': 1, 'distinct_customers': 1, 'total_battery_capacity_kwh': 206}},
        records=3, total_battery_capacity_kwh=392)

def test_vbckb32_battery_capacity_kwh_band(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    make(conn, "vehicle", battery_capacity_kwh=58, customer_id=rid(network['customer']))
    make(conn, "vehicle", battery_capacity_kwh=132, customer_id=rid(network['customer']))
    make(conn, "vehicle", battery_capacity_kwh=140, customer_id=rid(network['customer']))
    report = splits_people_b.vehicle_battery_capacity_kwh_band_split(conn)
    expect_rows(report, "vehicle_battery_capacity_kwh_band_rows", "battery_capacity_kwh_band",
        {
        'under_60kwh': {'records': 1, 'distinct_customers': 1,
            'total_battery_capacity_kwh': 58},
        '85_plus_kwh': {'records': 2, 'distinct_customers': 1,
            'total_battery_capacity_kwh': 272}},
        records=3, total_battery_capacity_kwh=330, count=3, zero='60_to_84kwh')

