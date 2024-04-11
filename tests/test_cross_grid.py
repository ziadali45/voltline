"""Cross-grid reports: estate attributes against demand. (seeded outcomes)."""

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
from voltline.domain import charging, cross_grid
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_city_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    cityss_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    cityss_point = make(conn, "charge_point", site_id=rid(cityss_site), vendor="Siemens")
    cityss_plug = make(conn, "connector", charge_point_id=rid(cityss_point), label="B1",
            standard="type2", max_power_kw=22)
    cityss_session = start_session(conn, network, connector_id=rid(cityss_plug),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(cityss_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_grid.site_city_sessions(conn, *DEC)
    by_cityss = {row["city"]: row for row in report["cities"]}
    assert by_cityss['unknown_city']["sites"] == 1
    assert by_cityss['unknown_city']["sessions"] == 1
    assert by_cityss['Berlin']["sites"] == 1
    assert by_cityss['Berlin']["sessions"] == 1
    assert by_cityss['Berlin']["energy_mwh"] == 10000000
    assert by_cityss['Berlin']["amount_cents"] == 500
    assert report["sessions"] == 2
    assert report["sites"] == 2


def test_connector_standard_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(network["connector"]), code="E-CCS", severity="high",
            status="open", source="telemetry", reported_at="2026-12-10T09:00:00Z")
    stdflt_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
            connector_id=rid(stdflt_plug), code="E-T2", severity="low", status="open",
            source="customer", reported_at="2026-12-11T09:00:00Z")
    seeded_fault(conn, rid(network["charge_point"]), "E-CP", "critical", datetime(2026, 12, 12,
            9, tzinfo=UTC))
    report = cross_grid.connector_standard_faults(conn, *DEC)
    by_stdflt = {row["standard"]: row for row in report["standards"]}
    assert by_stdflt['ccs']["connectors"] == 1
    assert by_stdflt['ccs']["faults"] == 1
    assert by_stdflt['ccs']["severe"] == 1
    assert by_stdflt['ccs']["open_faults"] == 1
    assert by_stdflt['type2']["connectors"] == 1
    assert by_stdflt['type2']["faults"] == 1
    assert by_stdflt['type2']["severe"] == 0
    assert by_stdflt['chademo']["connectors"] == 0
    assert report["faults"] == 2
    assert report["connectors"] == 2


def test_charge_point_model_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11)
    modss2_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens",
            model="Sicharge D")
    modss2_plug = make(conn, "connector", charge_point_id=rid(modss2_point), label="D1",
            standard="ccs", max_power_kw=150)
    modss2_session = start_session(conn, network, connector_id=rid(modss2_plug),
            started_at=datetime(2026, 12, 13, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(modss2_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 13, 11, tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_grid.charge_point_model_sessions(conn, *DEC)
    by_modss2 = {row["model"]: row for row in report["models"]}
    assert by_modss2['unknown_model']["charge_points"] == 1
    assert by_modss2['unknown_model']["sessions"] == 1
    assert by_modss2['Sicharge D']["charge_points"] == 1
    assert by_modss2['Sicharge D']["sessions"] == 1
    assert by_modss2['Sicharge D']["amount_cents"] == 950
    assert by_modss2['Terra 360']["charge_points"] == 1
    assert by_modss2['Terra 360']["sessions"] == 0
    assert report["sessions"] == 2


def test_site_status_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    sitres_site = make(conn, "site", status="maintenance", grid_capacity_kw=250)
    sitres_point = make(conn, "charge_point", site_id=rid(sitres_site), vendor="ABB")
    sitres_plug = make(conn, "connector", charge_point_id=rid(sitres_point), label="M1",
            standard="ccs")
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 11, tzinfo=UTC), status="no_show", hold_fee=300,
            connector=sitres_plug)
    report = cross_grid.site_status_reservations(conn, *DEC)
    by_sitres = {row["site_status"]: row for row in report["statuses"]}
    assert by_sitres['active']["sites"] == 1
    assert by_sitres['active']["reservations"] == 1
    assert by_sitres['active']["completed"] == 1
    assert by_sitres['active']["hold_fees_cents"] == 500
    assert by_sitres['maintenance']["sites"] == 1
    assert by_sitres['maintenance']["reservations"] == 1
    assert by_sitres['maintenance']["no_show"] == 1
    assert by_sitres['maintenance']["no_show_permille"] == 1000
    assert by_sitres['planned']["sites"] == 0
    assert report["reservations"] == 2


def test_load_event_cap_band_sites(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-10T17:00:00Z",
            ends_at="2026-12-10T19:00:00Z", cap_kw=200, reason="peak_shaving",
            status="completed")
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-11T17:00:00Z",
            ends_at="2026-12-11T18:00:00Z", cap_kw=80, reason="emergency", status="active")
    capband_site = make(conn, "site", status="maintenance", grid_capacity_kw=600)
    make(conn, "load_event", site_id=rid(capband_site), starts_at="2026-12-12T17:00:00Z",
            ends_at="2026-12-12T20:00:00Z", cap_kw=450, reason="grid_signal",
            status="scheduled")
    report = cross_grid.load_event_cap_band_sites(conn, *DEC)
    by_capband = {row["cap_band"]: row for row in report["bands"]}
    assert by_capband['200_to_399kw']["events"] == 1
    assert by_capband['200_to_399kw']["cap_kw_total"] == 200
    assert by_capband['200_to_399kw']["active_site_events"] == 1
    assert by_capband['under_100kw']["events"] == 1
    assert by_capband['under_100kw']["active_events"] == 1
    assert by_capband['400_plus_kw']["events"] == 1
    assert by_capband['400_plus_kw']["active_site_events"] == 0
    assert by_capband['100_to_199kw']["events"] == 0
    assert report["events"] == 3
    assert report["cap_kw_total"] == 730


def test_connector_power_band_reservations(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    pwres_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 12, tzinfo=UTC), status="no_show", hold_fee=200,
            connector=pwres_plug)
    report = cross_grid.connector_power_band_reservations(conn, *DEC)
    by_pwres = {row["power_band"]: row for row in report["bands"]}
    assert by_pwres['150_plus_kw']["connectors"] == 1
    assert by_pwres['150_plus_kw']["reservations"] == 1
    assert by_pwres['150_plus_kw']["completed"] == 1
    assert by_pwres['22_to_49kw']["connectors"] == 1
    assert by_pwres['22_to_49kw']["reservations"] == 1
    assert by_pwres['22_to_49kw']["no_show"] == 1
    assert by_pwres['22_to_49kw']["no_show_permille"] == 1000
    assert by_pwres['under_22kw']["connectors"] == 0
    assert report["reservations"] == 2
    assert report["hold_fees_cents"] == 700
