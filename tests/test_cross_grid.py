"""Cross-grid reports: estate attributes against demand. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    DEC,
    completed_session,
    expect_rows,
    fault_on,
    load_event_on,
    make,
    reservation_on,
    seeded_fault,
    session_on,
    type2_plug,
)
from voltline.domain import cross_grid
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_city_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    cityss_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    cityss_point = make(conn, "charge_point", site_id=rid(cityss_site), vendor="Siemens")
    cityss_plug = make(conn, "connector", charge_point_id=rid(cityss_point), label="B1",
            standard="type2", max_power_kw=22)
    session_on(conn, network, day=12, connector_id=rid(cityss_plug))
    report = cross_grid.site_city_sessions(conn, *DEC)
    expect_rows(report, "cities", "city", {
        "unknown_city": {"sites": 1, "sessions": 1},
        "Berlin": {"sites": 1, "sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
    }, sessions=2, sites=2)


def test_connector_standard_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(conn, network, code="E-CCS", severity="high", status="open", source="telemetry",
        reported_at="2026-12-10T09:00:00Z")
    stdflt_plug = type2_plug(conn, network)
    fault_on(conn, network, connector_id=rid(stdflt_plug), code="E-T2", severity="low",
        status="open", source="customer", reported_at="2026-12-11T09:00:00Z")
    seeded_fault(conn, rid(network["charge_point"]), "E-CP", "critical", datetime(2026, 12, 12,
            9, tzinfo=UTC))
    report = cross_grid.connector_standard_faults(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {"connectors": 1, "faults": 1, "severe": 1, "open_faults": 1},
        "type2": {"connectors": 1, "faults": 1, "severe": 0},
        "chademo": {"connectors": 0},
    }, faults=2, connectors=2)


def test_charge_point_model_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11)
    modss2_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens",
            model="Sicharge D")
    modss2_plug = make(conn, "connector", charge_point_id=rid(modss2_point), label="D1",
            standard="ccs", max_power_kw=150)
    session_on(conn, network, day=13, end_meter=21_000_000, connector_id=rid(modss2_plug))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_grid.charge_point_model_sessions(conn, *DEC)
    expect_rows(report, "models", "model", {
        "unknown_model": {"charge_points": 1, "sessions": 1},
        "Sicharge D": {"charge_points": 1, "sessions": 1, "amount_cents": 950},
        "Terra 360": {"charge_points": 1, "sessions": 0},
    }, sessions=2)


def test_site_status_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reservation_on(conn, network, day=10, status="completed", hold_fee=500)
    sitres_site = make(conn, "site", status="maintenance", grid_capacity_kw=250)
    sitres_point = make(conn, "charge_point", site_id=rid(sitres_site), vendor="ABB")
    sitres_plug = make(conn, "connector", charge_point_id=rid(sitres_point), label="M1",
            standard="ccs")
    reservation_on(conn, network, day=12, connector=sitres_plug, status="no_show", hold_fee=300)
    report = cross_grid.site_status_reservations(conn, *DEC)
    expect_rows(report, "statuses", "site_status", {
        "active": {"sites": 1, "reservations": 1, "completed": 1, "hold_fees_cents": 500},
        "maintenance": {"sites": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
        "planned": {"sites": 0},
    }, reservations=2)


def test_load_event_cap_band_sites(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event_on(conn, network, starts_at="2026-12-10T17:00:00Z", ends_at="2026-12-10T19:00:00Z",
        cap_kw=200, reason="peak_shaving", status="completed")
    load_event_on(conn, network, starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T18:00:00Z",
        cap_kw=80, reason="emergency", status="active")
    capband_site = make(conn, "site", status="maintenance", grid_capacity_kw=600)
    make(conn, "load_event", site_id=rid(capband_site), starts_at="2026-12-12T17:00:00Z",
            ends_at="2026-12-12T20:00:00Z", cap_kw=450, reason="grid_signal",
            status="scheduled")
    report = cross_grid.load_event_cap_band_sites(conn, *DEC)
    expect_rows(report, "bands", "cap_band", {
        "200_to_399kw": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
        "under_100kw": {"events": 1, "active_events": 1},
        "400_plus_kw": {"events": 1, "active_site_events": 0},
        "100_to_199kw": {"events": 0},
    }, events=3, cap_kw_total=730)


def test_connector_power_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    reservation_on(conn, network, day=10, status="completed", hold_fee=500)
    pwres_plug = type2_plug(conn, network)
    reservation_on(conn, network, day=12, hours=2, connector=pwres_plug, status="no_show",
        hold_fee=200)
    report = cross_grid.connector_power_band_reservations(conn, *DEC)
    expect_rows(report, "bands", "power_band", {
        "150_plus_kw": {"connectors": 1, "reservations": 1, "completed": 1},
        "22_to_49kw": {
            "connectors": 1,
            "reservations": 1,
            "no_show": 1,
            "no_show_permille": 1000,
        },
        "under_22kw": {"connectors": 0},
    }, reservations=2, hold_fees_cents=700)
