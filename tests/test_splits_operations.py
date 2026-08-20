"""Split reports in splits_operations over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_operations
from voltline.store import Record


def test_fs11_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "fault",
        {"status": "open", "reported_at": "2026-12-10T10:00:00Z", "code": "fs11-F1"},
        {"status": "open", "reported_at": "2026-12-11T11:00:00Z", "code": "fs11-F2"},
        {"status": "acknowledged", "reported_at": "2026-12-12T12:00:00Z", "code": "fs11-F3"},
        {"status": "acknowledged", "reported_at": "2026-11-15T10:00:00Z", "code": "fs11-F3-OUT"},
        charge_point_id=rid(network["charge_point"]),
        severity="low",
    )
    report = splits_operations.fault_status_split(conn, *DEC)
    expect_rows(
        report,
        "fault_status_rows",
        "status",
        {
            "open": {"records": 2, "distinct_charge_points": 1},
            "acknowledged": {"records": 1, "distinct_charge_points": 1},
        },
        records=3,
        count=5,
        zero="in_progress",
    )


def test_fs13_severity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "fault",
        severity="low",
        reported_at="2026-12-11T10:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs13-F1",
    )
    make(
        conn,
        "fault",
        severity="medium",
        reported_at="2026-12-12T11:00:00Z",
        status="open",
        charge_point_id=rid(network["charge_point"]),
        code="fs13-F2",
    )
    make(
        conn,
        "fault",
        severity="medium",
        reported_at="2026-12-13T12:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs13-F3",
    )
    make(
        conn,
        "fault",
        severity="medium",
        reported_at="2026-11-16T10:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs13-F3-OUT",
    )
    report = splits_operations.fault_severity_split(conn, *DEC)
    expect_rows(
        report,
        "fault_severity_rows",
        "severity",
        {
            "low": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 0,
                "acknowledged_records": 1,
            },
            "medium": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
        },
        records=3,
        count=4,
        zero="high",
    )


def test_fs11_source(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "fault",
        source="telemetry",
        reported_at="2026-12-11T10:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs11-F1",
        severity="low",
    )
    make(
        conn,
        "fault",
        source="customer",
        reported_at="2026-12-12T11:00:00Z",
        status="open",
        charge_point_id=rid(network["charge_point"]),
        code="fs11-F2",
        severity="low",
    )
    make(
        conn,
        "fault",
        source="customer",
        reported_at="2026-12-13T12:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs11-F3",
        severity="low",
    )
    make(
        conn,
        "fault",
        source="customer",
        reported_at="2026-11-16T10:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fs11-F3-OUT",
        severity="low",
    )
    report = splits_operations.fault_source_split(conn, *DEC)
    expect_rows(
        report,
        "fault_source_rows",
        "source",
        {
            "telemetry": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 0,
                "acknowledged_records": 1,
            },
            "customer": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
        },
        records=3,
        count=4,
        zero="operator",
    )


def test_fcps24_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fcps24_cp_b = make(
        conn, "charge_point", site_id=rid(network["site"]), status="faulted", serial="FCPS24-CP-B"
    )
    make(
        conn,
        "fault",
        reported_at="2026-12-10T10:00:00Z",
        status="open",
        charge_point_id=rid(network["charge_point"]),
        code="fcps24-F1",
        severity="low",
    )
    make(
        conn,
        "fault",
        reported_at="2026-12-11T11:00:00Z",
        status="acknowledged",
        charge_point_id=rid(network["charge_point"]),
        code="fcps24-F2",
        severity="low",
    )
    make(
        conn,
        "fault",
        reported_at="2026-12-12T12:00:00Z",
        status="open",
        charge_point_id=rid(fcps24_cp_b),
        code="fcps24-F3",
        severity="low",
    )
    make(
        conn,
        "fault",
        reported_at="2026-11-15T10:00:00Z",
        status="open",
        charge_point_id=rid(fcps24_cp_b),
        code="fcps24-F3-OUT",
        severity="low",
    )
    report = splits_operations.fault_charge_point_status_split(conn, *DEC)
    expect_rows(
        report,
        "fault_charge_point_status_rows",
        "charge_point_status",
        {
            "online": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
            "faulted": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 0,
            },
        },
        records=3,
        count=5,
        zero="offline",
    )


def test_fm10_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "fault",
        {"reported_at": "2026-12-12T10:00:00Z", "status": "open", "code": "fm10-F1"},
        {"reported_at": "2026-12-13T11:00:00Z", "status": "acknowledged", "code": "fm10-F2"},
        {"reported_at": "2026-11-12T12:00:00Z", "status": "open", "code": "fm10-F3"},
        charge_point_id=rid(network["charge_point"]),
        severity="low",
    )
    report = splits_operations.fault_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "fault_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
            "2026-11": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 0,
            },
        },
        records=3,
        count=2,
    )


def test_fw12_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "fault",
        {"reported_at": "2026-12-07T10:00:00Z", "status": "open", "code": "fw12-F1"},
        {"reported_at": "2026-12-14T11:00:00Z", "status": "acknowledged", "code": "fw12-F2"},
        {"reported_at": "2026-12-11T12:00:00Z", "status": "open", "code": "fw12-F3"},
        {"reported_at": "2026-11-17T10:00:00Z", "status": "open", "code": "fw12-F3-OUT"},
        charge_point_id=rid(network["charge_point"]),
        severity="low",
    )
    report = splits_operations.fault_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "fault_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
            "friday": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 0,
            },
        },
        records=3,
        count=7,
        zero="tuesday",
    )
