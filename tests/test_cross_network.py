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
    reservation_on,
    type2_plug,
)
from voltline.domain import charging, cross_network
from voltline.store import Record, rid


def test_connector_cable_fault_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    short = connector_on(
        conn, network, label="S", standard="ccs", max_power_kw=50, cable_length_m=2
    )
    long = connector_on(
        conn, network, label="L", standard="type2", max_power_kw=22, cable_length_m=6
    )
    fault_on(
        conn,
        network,
        connector_id=rid(short),
        code="CABLE-STRAIN",
        severity="critical",
        reported_at="2026-12-10T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        connector_id=rid(long),
        code="CABLE-WEAR",
        severity="low",
        status="resolved",
        reported_at="2026-12-11T09:00:00Z",
    )
    report = cross_network.connector_cable_fault_bands(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "cable_band",
        {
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
        },
        faults=2,
        connectors=3,
        open_faults=1,
    )


def test_site_country_charging(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18)
    eg_site = make(conn, "site", country_code="EG", grid_capacity_kw=300, status="active")
    eg_point = make(conn, "charge_point", site_id=rid(eg_site), max_power_kw=150, status="online")
    eg_plug = make(
        conn,
        "connector",
        charge_point_id=rid(eg_point),
        label="EG1",
        standard="ccs",
        max_power_kw=150,
    )
    eg_session = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(eg_plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=at(12, 10),
    )
    charging.stop_session(
        conn, rid(eg_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(12, 11)
    )
    report = cross_network.site_country_charging(conn, *DEC)
    expect_rows(
        report,
        "countries",
        "country_code",
        {
            "unknown": {"sites": 1, "sessions": 1, "amount_cents": 950},
            "EG": {
                "sessions": 1,
                "energy_mwh": 20_000_000,
                "session_share_permille": 500,
                "average_amount_milli_cents": 950_000,
            },
        },
        sessions=2,
        amount_cents=1900,
    )


def test_charge_point_model_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    volt = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        model="VoltBox X",
        max_power_kw=50,
        status="faulted",
    )
    make(
        conn,
        "fault",
        charge_point_id=rid(volt),
        code="PSU",
        severity="critical",
        reported_at="2026-12-10T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="FAN",
        severity="low",
        status="resolved",
        reported_at="2026-12-11T09:00:00Z",
    )
    report = cross_network.charge_point_model_faults(conn, *DEC)
    expect_rows(
        report,
        "models",
        "model",
        {
            "VoltBox X": {
                "charge_points": 1,
                "faults": 1,
                "severe": 1,
                "open_faults": 1,
                "faults_per_point_milli": 1000,
            },
            "unknown": {"resolved": 1, "severe_permille": 0},
        },
        faults=2,
        charge_points=2,
    )


def test_site_status_open_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(conn, network, code="GRID", severity="critical", reported_at="2026-12-10T09:00:00Z")
    works = make(conn, "site", grid_capacity_kw=200, status="maintenance")
    works_point = make(
        conn, "charge_point", site_id=rid(works), max_power_kw=50, status="maintenance"
    )
    make(
        conn,
        "fault",
        charge_point_id=rid(works_point),
        code="FAN",
        severity="low",
        reported_at="2026-12-11T09:00:00Z",
    )
    report = cross_network.site_status_open_faults(conn)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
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
        },
        open_faults=2,
        sites=2,
    )


def test_connector_standard_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    reservation_on(conn, network, day=11, hours=0, minutes=30, status="cancelled")
    type2 = type2_plug(conn, network)
    reservation_on(conn, network, day=12, connector=type2, status="no_show", hold_fee=300)
    report = cross_network.connector_standard_reservations(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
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
        },
        reservations=3,
        hold_fees_cents=800,
    )


def test_site_plug_density_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=18)
    make(conn, "site", grid_capacity_kw=100, status="planned")
    hub = make(conn, "site", grid_capacity_kw=600, status="active")
    hub_point = make(conn, "charge_point", site_id=rid(hub), max_power_kw=150, status="online")
    plugs = [
        make(
            conn,
            "connector",
            charge_point_id=rid(hub_point),
            label=f"P{n}",
            standard="ccs",
            max_power_kw=150,
        )
        for n in range(1, 5)
    ]
    hub_session = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(plugs[0]),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=at(12, 10),
    )
    charging.stop_session(
        conn, rid(hub_session), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(12, 11)
    )
    report = cross_network.site_plug_density_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "density_band",
        {
            "no_plugs": {"sites": 1, "connectors": 0, "sessions": 0},
            "single_plug": {
                "sites": 1,
                "connectors": 1,
                "sessions": 1,
                "amount_cents": 950,
                "session_share_permille": 500,
                "sessions_per_connector_milli": 1000,
                "sessions_per_site_milli": 1000,
                "average_amount_milli_cents": 950_000,
            },
            "two_or_three": {"sites": 0, "sessions": 0},
            "four_plus": {
                "sites": 1,
                "connectors": 4,
                "sessions": 1,
                "energy_mwh": 20_000_000,
                "sessions_per_connector_milli": 250,
            },
        },
        sites=3,
        connectors=5,
        sessions=2,
    )


def test_charge_point_plug_count_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault_on(conn, network, code="PSU", severity="critical", reported_at="2026-12-10T09:00:00Z")
    bare = make(
        conn, "charge_point", site_id=rid(network["site"]), max_power_kw=50, status="offline"
    )
    make(
        conn,
        "fault",
        charge_point_id=rid(bare),
        code="FAN",
        severity="low",
        status="resolved",
        reported_at="2026-12-11T09:00:00Z",
    )
    triple = make(
        conn, "charge_point", site_id=rid(network["site"]), max_power_kw=150, status="online"
    )
    for n in range(1, 4):
        make(
            conn,
            "connector",
            charge_point_id=rid(triple),
            label=f"Q{n}",
            standard="type2",
            max_power_kw=22,
        )
    make(
        conn,
        "fault",
        charge_point_id=rid(triple),
        code="LOCK",
        severity="medium",
        status="acknowledged",
        reported_at="2026-12-12T09:00:00Z",
    )
    report = cross_network.charge_point_plug_count_faults(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "plug_band",
        {
            "no_plugs": {
                "charge_points": 1,
                "connectors": 0,
                "faults": 1,
                "resolved": 1,
                "open_faults": 0,
                "open_permille": 0,
            },
            "single_plug": {
                "faults": 1,
                "severe": 1,
                "severe_permille": 1000,
                "open_permille": 1000,
                "faults_per_point_milli": 1000,
            },
            "two_plugs": {"charge_points": 0, "faults": 0},
            "three_plus": {"connectors": 3, "faults": 1, "severe": 0, "open_faults": 1},
        },
        charge_points=3,
        connectors=4,
        faults=3,
    )


def test_connector_point_power_ratio_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=18)
    derated = connector_on(conn, network, label="D", standard="ccs", max_power_kw=50)
    slow = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(derated),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=at(13, 10),
    )
    charging.stop_session(
        conn, rid(slow), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(13, 11)
    )
    connector_on(conn, network, label="H", standard="ccs", max_power_kw=100)
    connector_on(conn, network, label="O", standard="ccs", max_power_kw=300)
    report = cross_network.connector_point_power_ratio_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "ratio_band",
        {
            "under_half": {
                "connectors": 1,
                "sessions": 1,
                "energy_mwh": 20_000_000,
                "session_share_permille": 500,
                "customers": 1,
                "idle_minutes": 0,
                "average_energy_milli_mwh": 20_000_000_000,
            },
            "half_to_under": {"connectors": 1, "sessions": 0},
            "matched": {"connectors": 1, "sessions": 1, "amount_cents": 950},
            "over_point": {"connectors": 1, "sessions": 0, "session_share_permille": 0},
        },
        connectors=4,
        sessions=2,
        energy_mwh=40_000_000,
    )


def test_charge_point_model_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    volt = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        model="VoltBox X",
        max_power_kw=50,
        status="online",
    )
    volt_plug = make(
        conn, "connector", charge_point_id=rid(volt), label="V1", standard="ccs", max_power_kw=50
    )
    reservation_on(conn, network, day=12, connector=volt_plug, status="no_show", hold_fee=300)
    report = cross_network.charge_point_model_reservations(conn, *DEC)
    expect_rows(
        report,
        "models",
        "model",
        {
            "unknown": {
                "charge_points": 1,
                "connectors": 1,
                "reservations": 1,
                "completed": 1,
                "completion_permille": 1000,
                "reservations_per_point_milli": 1000,
                "hold_fees_cents": 500,
            },
            "VoltBox X": {
                "reservations": 1,
                "no_show": 1,
                "no_show_permille": 1000,
                "customers": 1,
                "hold_fees_cents": 300,
            },
        },
        charge_points=2,
        reservations=2,
        hold_fees_cents=800,
    )


def test_site_timezone_reservations(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    cairo = make(conn, "site", timezone="Africa/Cairo", grid_capacity_kw=300, status="active")
    cairo_point = make(conn, "charge_point", site_id=rid(cairo), max_power_kw=150, status="online")
    cairo_plug = make(
        conn,
        "connector",
        charge_point_id=rid(cairo_point),
        label="EG1",
        standard="ccs",
        max_power_kw=150,
    )
    reservation_on(conn, network, day=12, connector=cairo_plug, status="cancelled", hold_fee=200)
    report = cross_network.site_timezone_reservations(conn, *DEC)
    expect_rows(
        report,
        "timezones",
        "timezone",
        {
            "UTC": {
                "sites": 1,
                "reservations": 1,
                "completed": 1,
                "completion_permille": 1000,
                "reservations_per_site_milli": 1000,
                "average_hold_fee_milli_cents": 500_000,
            },
            "Africa/Cairo": {
                "sites": 1,
                "charge_points": 1,
                "connectors": 1,
                "reservations": 1,
                "cancelled": 1,
                "completion_permille": 0,
                "average_hold_fee_milli_cents": 200_000,
            },
        },
        sites=2,
        reservations=2,
        hold_fees_cents=700,
    )


def test_site_standard_mix_open_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault_on(conn, network, code="GRID", severity="critical", reported_at="2026-12-10T09:00:00Z")
    mixed = make(conn, "site", grid_capacity_kw=300, status="active")
    mixed_point = make(conn, "charge_point", site_id=rid(mixed), max_power_kw=150, status="online")
    make(
        conn,
        "connector",
        charge_point_id=rid(mixed_point),
        label="M1",
        standard="ccs",
        max_power_kw=150,
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(mixed_point),
        label="M2",
        standard="type2",
        max_power_kw=22,
    )
    make(
        conn,
        "fault",
        charge_point_id=rid(mixed_point),
        code="FAN",
        severity="low",
        reported_at="2026-12-11T09:00:00Z",
    )
    make(conn, "site", grid_capacity_kw=100, status="planned")
    report = cross_network.site_standard_mix_open_faults(conn)
    expect_rows(
        report,
        "bands",
        "mix_band",
        {
            "no_plugs": {"sites": 1, "connectors": 0, "open_faults": 0},
            "single_standard": {
                "sites": 1,
                "connectors": 1,
                "open_faults": 1,
                "severe_open": 1,
                "severe_permille": 1000,
                "open_per_site_milli": 1000,
            },
            "two_standards": {
                "sites": 1,
                "connectors": 2,
                "open_faults": 1,
                "severe_open": 0,
                "connectors_per_site_milli": 2000,
            },
            "three_plus": {"sites": 0, "open_faults": 0},
        },
        sites=3,
        connectors=3,
        open_faults=2,
    )
