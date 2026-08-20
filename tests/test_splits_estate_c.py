"""Split reports in splits_estate_c over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make, make_many_at, rid
from voltline.domain import splits_estate_c
from voltline.store import Record


def test_cmpkb26_max_power_kw_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "connector",
        {"max_power_kw": 22, "status": "available"},
        {"max_power_kw": 30, "status": "charging"},
        {"max_power_kw": 380, "status": "available"},
    )
    report = splits_estate_c.connector_max_power_kw_band_split(conn)
    expect_rows(
        report,
        "connector_max_power_kw_band_rows",
        "max_power_kw_band",
        {
            "under_50kw": {
                "records": 2,
                "distinct_charge_points": 1,
                "available_records": 1,
                "charging_records": 1,
                "total_max_power_kw": 52,
            },
            "150_plus_kw": {
                "records": 2,
                "distinct_charge_points": 1,
                "available_records": 2,
                "charging_records": 0,
                "total_max_power_kw": 530,
            },
        },
        records=4,
        total_max_power_kw=582,
        count=3,
        zero="50_to_149kw",
    )


def test_cclmb28_cable_length_m_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "connector",
        {"cable_length_m": 3, "status": "charging", "max_power_kw": 69},
        {"cable_length_m": 14, "status": "available", "max_power_kw": 96},
        {"cable_length_m": 15, "status": "charging", "max_power_kw": 1059},
    )
    report = splits_estate_c.connector_cable_length_m_band_split(conn)
    expect_rows(
        report,
        "connector_cable_length_m_band_rows",
        "cable_length_m_band",
        {
            "under_5m": {
                "records": 1,
                "distinct_charge_points": 1,
                "available_records": 0,
                "charging_records": 1,
                "total_max_power_kw": 69,
            },
            "10_plus_m": {
                "records": 3,
                "distinct_charge_points": 1,
                "available_records": 2,
                "charging_records": 1,
                "total_max_power_kw": 1305,
            },
        },
        records=4,
        total_max_power_kw=1374,
        count=3,
        zero="5_to_9m",
    )


def test_ccps28_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ccps28_cp_b = make(
        conn, "charge_point", site_id=rid(network["site"]), status="offline", serial="CCPS28-CP-B"
    )
    make(
        conn,
        "connector",
        status="charging",
        max_power_kw=72,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "connector",
        status="available",
        max_power_kw=102,
        charge_point_id=rid(network["charge_point"]),
    )
    make(conn, "connector", status="charging", max_power_kw=1068, charge_point_id=rid(ccps28_cp_b))
    report = splits_estate_c.connector_charge_point_status_split(conn)
    expect_rows(
        report,
        "connector_charge_point_status_rows",
        "charge_point_status",
        {
            "online": {
                "records": 3,
                "distinct_charge_points": 1,
                "available_records": 2,
                "charging_records": 1,
                "total_max_power_kw": 324,
            },
            "offline": {
                "records": 1,
                "distinct_charge_points": 1,
                "available_records": 0,
                "charging_records": 1,
                "total_max_power_kw": 1068,
            },
        },
        records=4,
        total_max_power_kw=1392,
        count=5,
        zero="faulted",
    )
