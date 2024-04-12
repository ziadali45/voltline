"""Cross-network reports (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    fault_on,
    make,
    seeded_booking,
    type2_plug,
)
from voltline.domain import charging, cross_network
from voltline.store import Record, rid


def test_connector_cable_fault_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    short =connector_on(conn, network, label="S", standard="ccs", max_power_kw=50, cable_length_m=2)
    long =connector_on(conn, network, label="L", standard="type2", max_power_kw=22,
        cable_length_m=6)
    fault_on(conn, network, connector_id=rid(short), code="CABLE-STRAIN", severity="critical",
        reported_at="2026-12-10T09:00:00Z")
    fault_on(conn, network, connector_id=rid(long), code="CABLE-WEAR", severity="low",
        status="resolved", reported_at="2026-12-11T09:00:00Z")
    report = cross_network.connector_cable_fault_bands(conn, *DEC)
    expect_rows(report, "bands", "cable_band", {
        "unknown": {"connectors": 1, "faults": 0},
        "short": {
            "faults": 1,
            "severe": 1,
            "open_faults": 1,
            "faults_per_connector_milli": 1000,
            "severe_permille": 1000,
        },
        "standard": {"connectors": 0},
        "long": {"faults": 1, "severe_permille": 0},
    }, faults=2, connectors=3, open_faults=1)


def test_site_country_charging(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18)
    eg_site = make(conn, "site", country_code="EG", grid_capacity_kw=300,
                   status="active")
    eg_point = make(conn, "charge_point", site_id=rid(eg_site),
                    max_power_kw=150, status="online")
    eg_plug = make(conn, "connector", charge_point_id=rid(eg_point),
                   label="EG1", standard="ccs", max_power_kw=150)
    eg_session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(eg_plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=at(12, 10))
    charging.stop_session(
        conn, rid(eg_session), actor=ACTOR, end_meter_mwh=21_000_000,
        ended_at=at(12, 11))
    report = cross_network.site_country_charging(conn, *DEC)
    expect_rows(report, "countries", "country_code", {
        "unknown": {"sites": 1, "sessions": 1, "amount_cents": 950},
        "EG": {
            "sessions": 1,
            "energy_mwh": 20_000_000,
            "session_share_permille": 500,
            "average_amount_milli_cents": 950_000,
        },
    }, sessions=2, amount_cents=1900)


def test_charge_point_model_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    volt = make(conn, "charge_point", site_id=rid(network["site"]),
                model="VoltBox X", max_power_kw=50, status="faulted")
    make(conn, "fault", charge_point_id=rid(volt), code="PSU",
         severity="critical", reported_at="2026-12-10T09:00:00Z")
    fault_on(conn, network, code="FAN", severity="low", status="resolved",
        reported_at="2026-12-11T09:00:00Z")
    report = cross_network.charge_point_model_faults(conn, *DEC)
    expect_rows(report, "models", "model", {
        "VoltBox X": {
            "charge_points": 1,
            "faults": 1,
            "severe": 1,
            "open_faults": 1,
            "faults_per_point_milli": 1000,
        },
        "unknown": {"resolved": 1, "severe_permille": 0},
    }, faults=2, charge_points=2)


def test_site_status_open_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(conn, network, code="GRID", severity="critical", reported_at="2026-12-10T09:00:00Z")
    works = make(conn, "site", grid_capacity_kw=200, status="maintenance")
    works_point = make(conn, "charge_point", site_id=rid(works),
                       max_power_kw=50, status="maintenance")
    make(conn, "fault", charge_point_id=rid(works_point), code="FAN",
         severity="low", reported_at="2026-12-11T09:00:00Z")
    report = cross_network.site_status_open_faults(conn)
    expect_rows(report, "statuses", "site_status", {
        "active": {
            "sites": 1,
            "connectors": 1,
            "open_faults": 1,
            "severe_open": 1,
            "severe_permille": 1000,
        },
        "maintenance": {"open_faults": 1, "severe_open": 0},
        "planned": {"sites": 0},
        "decommissioned": {"open_faults": 0},
    }, open_faults=2, sites=2)


def test_connector_standard_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"],
                   at(10, 10),
                   at(10, 11),
                   status="completed", hold_fee=500)
    seeded_booking(conn, network, network["customer"],
                   at(11, 10),
                   at(11, 10, 30),
                   status="cancelled")
    type2 = type2_plug(conn, network)
    seeded_booking(conn, network, network["customer"],
                   at(12, 10),
                   at(12, 11),
                   status="no_show", hold_fee=300, connector=type2)
    report = cross_network.connector_standard_reservations(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {
            "connectors": 1,
            "reservations": 2,
            "completed": 1,
            "cancelled": 1,
            "hold_fees_cents": 500,
            "held_minutes": 90,
            "average_held_milli_minutes": 45_000,
        },
        "type2": {"no_show": 1, "no_show_permille": 1000},
        "chademo": {"reservations": 0},
    }, reservations=3, hold_fees_cents=800)
