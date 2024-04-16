"""Cross-site reports: estate attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    make,
    seeded_booking,
    seeded_fault,
    start_session,
)
from voltline.domain import charging, cross_sites, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_timezone_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    sitzone_site = make(conn, "site", timezone="Europe/Berlin")
    sitzone_point = make(conn, "charge_point",
                         site_id=rid(sitzone_site))
    sitzone_plug = make(conn, "connector",
                        charge_point_id=rid(sitzone_point),
                        label="B1", standard="type2")
    sitzone_session = start_session(
        conn, network, connector_id=rid(sitzone_plug),
        started_at=at(12, 10))
    charging.stop_session(conn, rid(sitzone_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 12, 11,
                                            tzinfo=UTC))
    report = cross_sites.site_timezone_sessions(conn, *DEC)
    expect_rows(report, "timezones", "timezone", {
        "UTC": {"sites": 1, "sessions": 1},
        "Europe/Berlin": { "sites": 1, "sessions": 1, "amount_cents": 950,
            "session_share_permille": 500},
    }, sessions=2, sites=2)


def test_charge_point_vendor_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    vendss_point = make(conn, "charge_point",
                        site_id=rid(network["site"]),
                        vendor="Siemens", model="Sicharge")
    vendss_plug = make(conn, "connector",
                       charge_point_id=rid(vendss_point),
                       label="S1", standard="ccs")
    vendss_session = start_session(
        conn, network, connector_id=rid(vendss_plug),
        started_at=at(13, 10))
    charging.stop_session(conn, rid(vendss_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 13, 11,
                                            tzinfo=UTC))
    report = cross_sites.charge_point_vendor_sessions(conn, *DEC)
    expect_rows(report, "vendors", "vendor", {
        "unknown_vendor": {"sessions": 1, "amount_cents": 950},
        "Siemens": { "charge_points": 1, "sessions": 1, "energy_mwh": 10000000,
            "amount_cents": 500},
    }, sessions=2, amount_cents=1450)


def test_connector_cable_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=11)
    cabss_long = connector_on(conn, network, label="L12", standard="ccs", cable_length_m=12)
    cabss_session = start_session(
        conn, network, connector_id=rid(cabss_long),
        started_at=at(14, 10))
    charging.stop_session(conn, rid(cabss_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 14, 11,
                                            tzinfo=UTC))
    connector_on(conn, network, label="S3", standard="type2", cable_length_m=3)
    report = cross_sites.connector_cable_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "cable_band", {
        "unknown": {"connectors": 1, "sessions": 1},
        "10_plus_m": {"connectors": 1, "sessions": 1},
        "under_5m": {"connectors": 1, "sessions": 0},
        "5_to_9m": {"connectors": 0},
    }, sessions=2, connectors=3)


def test_site_grid_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-GRID",
                 "high", at(10, 9))
    gridflt_site = make(conn, "site", grid_capacity_kw=1200)
    gridflt_point = make(conn, "charge_point",
                         site_id=rid(gridflt_site))
    gridflt_fault = seeded_fault(
        conn, rid(gridflt_point), "E-BIG", "critical",
        at(11, 9))
    faults.resolve_fault(
        conn, rid(gridflt_fault), actor=ACTOR,
        moment=at(12, 9))
    report = cross_sites.site_grid_band_faults(conn, *DEC)
    expect_rows(report, "bands", "grid_band", {
        "200_to_499kw": {"sites": 1, "faults": 1, "severe": 1, "open_faults": 1},
        "1000_plus_kw": {"sites": 1, "faults": 1, "critical": 1, "resolved_faults": 1},
        "under_200kw": {"sites": 0},
    }, faults=2)


def test_charge_point_firmware_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-FW1",
                 "high", at(10, 8))
    fwflt_point = make(conn, "charge_point",
                       site_id=rid(network["site"]),
                       vendor="Siemens", firmware_version="2.1.0")
    seeded_fault(conn, rid(fwflt_point), "E-FW2", "low",
                 at(11, 8))
    make(conn, "charge_point", site_id=rid(network["site"]),
         vendor="ABB", firmware_version="2.1.0")
    report = cross_sites.charge_point_firmware_faults(conn, *DEC)
    expect_rows(report, "versions", "firmware_version", {
        "1.0.0": {"charge_points": 1, "faults": 1, "severe": 1, "faults_per_point_milli": 1000},
        "2.1.0": {"charge_points": 2, "faults": 1, "severe": 0, "faults_per_point_milli": 500},
    }, faults=2, charge_points=3)


def test_connector_status_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"],
                   at(10, 10),
                   at(10, 11),
                   status="completed", hold_fee=500)
    cnres_faulted = make(
        conn, "connector",
        charge_point_id=rid(network["charge_point"]),
        label="F1", standard="ccs", status="faulted")
    seeded_booking(conn, network, network["customer"],
                   at(12, 10),
                   at(12, 10, 30),
                   status="no_show", hold_fee=300,
                   connector=cnres_faulted)
    report = cross_sites.connector_status_reservations(conn, *DEC)
    expect_rows(report, "statuses", "connector_status", {
        "available": { "connectors": 1, "reservations": 1, "completed": 1,
            "hold_fees_cents": 500},
        "faulted": {"connectors": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
        "charging": {"connectors": 0},
    }, reservations=2, hold_fees_cents=800)
