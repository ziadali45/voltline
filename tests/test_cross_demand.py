"""Cross-demand reports: when and where charging happens. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, seeded_booking, start_session
from voltline.domain import charging, cross_demand
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_start_hour_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    hourband_evening = start_session(conn, network, started_at=datetime(2026, 12, 12, 18, 30,
            tzinfo=UTC))
    charging.stop_session(conn, rid(hourband_evening), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 19, 30, tzinfo=UTC))
    hourband_night = start_session(conn, network, started_at=datetime(2026, 12, 13, 2,
            tzinfo=UTC))
    charging.stop_session(conn, rid(hourband_night), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 13, 3, tzinfo=UTC))
    report = cross_demand.session_start_hour_band_customers(conn, *DEC)
    by_hourband = {row["hour_band"]: row for row in report["bands"]}
    assert by_hourband['morning']["sessions"] == 1
    assert by_hourband['morning']["amount_cents"] == 950
    assert by_hourband['evening']["sessions"] == 1
    assert by_hourband['evening']["energy_mwh"] == 10000000
    assert by_hourband['night']["sessions"] == 1
    assert by_hourband['night']["customers"] == 1
    assert by_hourband['afternoon']["sessions"] == 0
    assert report["sessions"] == 3


def test_reservation_start_hour_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 11, 18, tzinfo=UTC),
            datetime(2026, 12, 11, 19, tzinfo=UTC), status="no_show", hold_fee=300)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 12, 2, tzinfo=UTC),
            datetime(2026, 12, 12, 3, tzinfo=UTC), status="booked", hold_fee=200)
    report = cross_demand.reservation_start_hour_band_outcomes(conn, *DEC)
    by_reshour = {row["hour_band"]: row for row in report["bands"]}
    assert by_reshour['morning']["reservations"] == 1
    assert by_reshour['morning']["completed"] == 1
    assert by_reshour['evening']["reservations"] == 1
    assert by_reshour['evening']["no_show"] == 1
    assert by_reshour['evening']["no_show_permille"] == 1000
    assert by_reshour['night']["reservations"] == 1
    assert by_reshour['night']["booked"] == 1
    assert by_reshour['afternoon']["reservations"] == 0
    assert report["reservations"] == 3


def test_site_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    sitess_site = make(conn, "site", status="active", grid_capacity_kw=300, city="Hull")
    sitess_point = make(conn, "charge_point", site_id=rid(sitess_site), vendor="ABB")
    sitess_plug = make(conn, "connector", charge_point_id=rid(sitess_point), label="M1",
            standard="ccs")
    sitess_session = start_session(conn, network, connector_id=rid(sitess_plug),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(sitess_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    # Sold while active, in maintenance afterwards.
    conn.execute("UPDATE sites SET status = 'maintenance'" " WHERE id = ?", (rid(sitess_site),))
    sitess_planned = make(conn, "site", status="planned", grid_capacity_kw=500, city="Bath")
    sitess_planned_point = make(conn, "charge_point", site_id=rid(sitess_planned),
            max_power_kw=150)
    make(conn, "connector", charge_point_id=rid(sitess_planned_point), label="P1",
            standard="ccs")
    report = cross_demand.site_status_sessions(conn, *DEC)
    by_sitess = {row["site_status"]: row for row in report["statuses"]}
    assert by_sitess['active']["sites"] == 1
    assert by_sitess['active']["sessions"] == 1
    assert by_sitess['active']["amount_cents"] == 950
    assert by_sitess['maintenance']["sites"] == 1
    assert by_sitess['maintenance']["sessions"] == 1
    assert by_sitess['maintenance']["energy_mwh"] == 10000000
    assert by_sitess['planned']["sites"] == 1
    assert by_sitess['planned']["sessions"] == 0
    assert by_sitess['decommissioned']["sites"] == 0
    assert report["sessions"] == 2


def test_connector_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11)
    cnstat_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="F2", standard="ccs", max_power_kw=150)
    cnstat_session = start_session(conn, network, connector_id=rid(cnstat_plug),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(cnstat_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    # Sold while available, faulted afterwards.
    conn.execute("UPDATE connectors SET status = 'faulted'" " WHERE id = ?",
            (rid(cnstat_plug),))
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="O1",
            standard="type2", max_power_kw=22, status="offline")
    report = cross_demand.connector_status_sessions(conn, *DEC)
    by_cnstat = {row["connector_status"]: row for row in report["statuses"]}
    assert by_cnstat['available']["connectors"] == 1
    assert by_cnstat['available']["sessions"] == 1
    assert by_cnstat['faulted']["connectors"] == 1
    assert by_cnstat['faulted']["sessions"] == 1
    assert by_cnstat['faulted']["amount_cents"] == 950
    assert by_cnstat['offline']["connectors"] == 1
    assert by_cnstat['offline']["sessions"] == 0
    assert by_cnstat['charging']["connectors"] == 0
    assert report["sessions"] == 2


def test_customer_joined_month_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=12)
    joinmo_old = make(conn, "customer", joined_on="2025-06-15", email="june25@example.com")
    completed_session(conn, network, day=14, customer=joinmo_old)
    make(conn, "customer", joined_on="2026-12-01", email="dec26@example.com")
    report = cross_demand.customer_joined_month_sessions(conn, *DEC)
    by_joinmo = {row["joined_month"]: row for row in report["months"]}
    assert by_joinmo['unknown']["customers"] == 1
    assert by_joinmo['unknown']["sessions"] == 1
    assert by_joinmo['2025-06']["customers"] == 1
    assert by_joinmo['2025-06']["sessions"] == 1
    assert by_joinmo['2025-06']["amount_cents"] == 950
    assert by_joinmo['2025-06']["sessions_per_customer_milli"] == 1000
    assert by_joinmo['2026-12']["customers"] == 1
    assert by_joinmo['2026-12']["sessions"] == 0
    assert report["customers"] == 3
    assert report["sessions"] == 2


def test_session_energy_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=12, end_meter=6_000_000)
    completed_session(conn, network, day=14, end_meter=56_000_000)
    report = cross_demand.session_energy_band_customers(conn, *DEC)
    by_energyband = {row["energy_band"]: row for row in report["bands"]}
    assert by_energyband['20_to_49kwh']["sessions"] == 1
    assert by_energyband['20_to_49kwh']["energy_mwh"] == 20000000
    assert by_energyband['20_to_49kwh']["amount_cents"] == 950
    assert by_energyband['5_to_19kwh']["sessions"] == 1
    assert by_energyband['5_to_19kwh']["energy_mwh"] == 5000000
    assert by_energyband['5_to_19kwh']["amount_cents"] == 275
    assert by_energyband['50_plus_kwh']["sessions"] == 1
    assert by_energyband['50_plus_kwh']["energy_mwh"] == 55000000
    assert by_energyband['50_plus_kwh']["amount_cents"] == 2525
    assert by_energyband['under_5kwh']["sessions"] == 0
    assert report["sessions"] == 3
    assert report["energy_mwh"] == 80000000
