"""Cross-site reports: estate attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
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
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(sitzone_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 12, 11,
                                            tzinfo=UTC))
    report = cross_sites.site_timezone_sessions(conn, *DEC)
    by_sitzone = {row["timezone"]: row for row in report["timezones"]}
    assert by_sitzone['UTC']["sites"] == 1
    assert by_sitzone['UTC']["sessions"] == 1
    assert by_sitzone['Europe/Berlin']["sites"] == 1
    assert by_sitzone['Europe/Berlin']["sessions"] == 1
    assert by_sitzone['Europe/Berlin']["amount_cents"] == 950
    assert by_sitzone['Europe/Berlin']["session_share_permille"] == 500
    assert report["sessions"] == 2
    assert report["sites"] == 2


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
        started_at=datetime(2026, 12, 13, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(vendss_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 13, 11,
                                            tzinfo=UTC))
    report = cross_sites.charge_point_vendor_sessions(conn, *DEC)
    by_vendss = {row["vendor"]: row for row in report["vendors"]}
    assert by_vendss['unknown_vendor']["sessions"] == 1
    assert by_vendss['unknown_vendor']["amount_cents"] == 950
    assert by_vendss['Siemens']["charge_points"] == 1
    assert by_vendss['Siemens']["sessions"] == 1
    assert by_vendss['Siemens']["energy_mwh"] == 10000000
    assert by_vendss['Siemens']["amount_cents"] == 500
    assert report["sessions"] == 2
    assert report["amount_cents"] == 1450


def test_connector_cable_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=11)
    cabss_long = make(conn, "connector",
                      charge_point_id=rid(network["charge_point"]),
                      label="L12", standard="ccs",
                      cable_length_m=12)
    cabss_session = start_session(
        conn, network, connector_id=rid(cabss_long),
        started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(cabss_session),
                          actor=ACTOR, end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 14, 11,
                                            tzinfo=UTC))
    make(conn, "connector",
         charge_point_id=rid(network["charge_point"]),
         label="S3", standard="type2", cable_length_m=3)
    report = cross_sites.connector_cable_band_sessions(conn, *DEC)
    by_cabss = {row["cable_band"]: row for row in report["bands"]}
    assert by_cabss['unknown']["connectors"] == 1
    assert by_cabss['unknown']["sessions"] == 1
    assert by_cabss['10_plus_m']["connectors"] == 1
    assert by_cabss['10_plus_m']["sessions"] == 1
    assert by_cabss['under_5m']["connectors"] == 1
    assert by_cabss['under_5m']["sessions"] == 0
    assert by_cabss['5_to_9m']["connectors"] == 0
    assert report["sessions"] == 2
    assert report["connectors"] == 3


def test_site_grid_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-GRID",
                 "high", datetime(2026, 12, 10, 9, tzinfo=UTC))
    gridflt_site = make(conn, "site", grid_capacity_kw=1200)
    gridflt_point = make(conn, "charge_point",
                         site_id=rid(gridflt_site))
    gridflt_fault = seeded_fault(
        conn, rid(gridflt_point), "E-BIG", "critical",
        datetime(2026, 12, 11, 9, tzinfo=UTC))
    faults.resolve_fault(
        conn, rid(gridflt_fault), actor=ACTOR,
        moment=datetime(2026, 12, 12, 9, tzinfo=UTC))
    report = cross_sites.site_grid_band_faults(conn, *DEC)
    by_gridflt = {row["grid_band"]: row for row in report["bands"]}
    assert by_gridflt['200_to_499kw']["sites"] == 1
    assert by_gridflt['200_to_499kw']["faults"] == 1
    assert by_gridflt['200_to_499kw']["severe"] == 1
    assert by_gridflt['200_to_499kw']["open_faults"] == 1
    assert by_gridflt['1000_plus_kw']["sites"] == 1
    assert by_gridflt['1000_plus_kw']["faults"] == 1
    assert by_gridflt['1000_plus_kw']["critical"] == 1
    assert by_gridflt['1000_plus_kw']["resolved_faults"] == 1
    assert by_gridflt['under_200kw']["sites"] == 0
    assert report["faults"] == 2


def test_charge_point_firmware_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-FW1",
                 "high", datetime(2026, 12, 10, 8, tzinfo=UTC))
    fwflt_point = make(conn, "charge_point",
                       site_id=rid(network["site"]),
                       vendor="Siemens", firmware_version="2.1.0")
    seeded_fault(conn, rid(fwflt_point), "E-FW2", "low",
                 datetime(2026, 12, 11, 8, tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]),
         vendor="ABB", firmware_version="2.1.0")
    report = cross_sites.charge_point_firmware_faults(conn, *DEC)
    by_fwflt = {row["firmware_version"]: row for row in report["versions"]}
    assert by_fwflt['1.0.0']["charge_points"] == 1
    assert by_fwflt['1.0.0']["faults"] == 1
    assert by_fwflt['1.0.0']["severe"] == 1
    assert by_fwflt['1.0.0']["faults_per_point_milli"] == 1000
    assert by_fwflt['2.1.0']["charge_points"] == 2
    assert by_fwflt['2.1.0']["faults"] == 1
    assert by_fwflt['2.1.0']["severe"] == 0
    assert by_fwflt['2.1.0']["faults_per_point_milli"] == 500
    assert report["faults"] == 2
    assert report["charge_points"] == 3


def test_connector_status_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 10, 10, tzinfo=UTC),
                   datetime(2026, 12, 10, 11, tzinfo=UTC),
                   status="completed", hold_fee=500)
    cnres_faulted = make(
        conn, "connector",
        charge_point_id=rid(network["charge_point"]),
        label="F1", standard="ccs", status="faulted")
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 12, 10, tzinfo=UTC),
                   datetime(2026, 12, 12, 10, 30, tzinfo=UTC),
                   status="no_show", hold_fee=300,
                   connector=cnres_faulted)
    report = cross_sites.connector_status_reservations(conn, *DEC)
    by_cnres = {row["connector_status"]: row for row in report["statuses"]}
    assert by_cnres['available']["connectors"] == 1
    assert by_cnres['available']["reservations"] == 1
    assert by_cnres['available']["completed"] == 1
    assert by_cnres['available']["hold_fees_cents"] == 500
    assert by_cnres['faulted']["connectors"] == 1
    assert by_cnres['faulted']["reservations"] == 1
    assert by_cnres['faulted']["no_show"] == 1
    assert by_cnres['faulted']["no_show_permille"] == 1000
    assert by_cnres['charging']["connectors"] == 0
    assert report["reservations"] == 2
    assert report["hold_fees_cents"] == 800
