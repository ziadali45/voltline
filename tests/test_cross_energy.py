"""Cross-energy reports: meter energy against estate. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, completed_session, make, seeded_fault, start_session
from voltline.domain import charging, cross_energy
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_meter_power_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mpband_first = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(mpband_first),
            recorded_at="2026-12-10T10:15:00Z", meter_mwh=6_000_000, power_kw_milli=60_000)
    make(conn, "meter_reading", session_id=rid(mpband_first),
            recorded_at="2026-12-10T10:45:00Z", meter_mwh=16_000_000, power_kw_milli=45_000)
    mpband_second = completed_session(conn, network, day=11)
    make(conn, "meter_reading", session_id=rid(mpband_second),
            recorded_at="2026-12-11T10:30:00Z", meter_mwh=5_000_000)
    report = cross_energy.meter_power_band_sessions(conn, *DEC)
    by_mpband = {row["power_band"]: row for row in report["bands"]}
    assert by_mpband['50_plus_kw']["readings"] == 1
    assert by_mpband['50_plus_kw']["sessions"] == 1
    assert by_mpband['50_plus_kw']["max_power_kw_milli"] == 60000
    assert by_mpband['22_to_49kw']["readings"] == 1
    assert by_mpband['22_to_49kw']["average_power_kw_milli"] == 45000
    assert by_mpband['unknown']["readings"] == 1
    assert by_mpband['under_7kw']["readings"] == 0
    assert report["readings"] == 3


def test_session_duration_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    durmeter_long = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(durmeter_long),
            recorded_at="2026-12-10T10:20:00Z", meter_mwh=8_000_000, power_kw_milli=55_000)
    make(conn, "meter_reading", session_id=rid(durmeter_long),
            recorded_at="2026-12-10T10:50:00Z", meter_mwh=18_000_000, power_kw_milli=40_000)
    durmeter_short = start_session(conn, network, started_at=datetime(2026, 12, 12, 10,
            tzinfo=UTC))
    charging.stop_session(conn, rid(durmeter_short), actor=ACTOR, end_meter_mwh=6_000_000,
            ended_at=datetime(2026, 12, 12, 10, 20, tzinfo=UTC))
    make(conn, "meter_reading", session_id=rid(durmeter_short),
            recorded_at="2026-12-12T10:10:00Z", meter_mwh=3_500_000, power_kw_milli=30_000)
    report = cross_energy.session_duration_band_meter_readings(conn, *DEC)
    by_durmeter = {row["duration_band"]: row for row in report["bands"]}
    assert by_durmeter['60_to_119m']["sessions"] == 1
    assert by_durmeter['60_to_119m']["readings"] == 2
    assert by_durmeter['60_to_119m']["readings_per_session_milli"] == 2000
    assert by_durmeter['60_to_119m']["max_power_kw_milli"] == 55000
    assert by_durmeter['under_30m']["sessions"] == 1
    assert by_durmeter['under_30m']["readings"] == 1
    assert by_durmeter['120_plus_m']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["readings"] == 3


def test_connector_power_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cpmeter_rapid = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(cpmeter_rapid),
            recorded_at="2026-12-10T10:30:00Z", meter_mwh=11_000_000, power_kw_milli=60_000)
    cpmeter_slow_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    cpmeter_slow = start_session(conn, network, connector_id=rid(cpmeter_slow_plug),
            started_at=datetime(2026, 12, 13, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(cpmeter_slow), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 13, 11, tzinfo=UTC))
    make(conn, "meter_reading", session_id=rid(cpmeter_slow),
            recorded_at="2026-12-13T10:30:00Z", meter_mwh=6_000_000, power_kw_milli=20_000)
    report = cross_energy.connector_power_band_meter_readings(conn, *DEC)
    by_cpmeter = {row["power_band"]: row for row in report["bands"]}
    assert by_cpmeter['150_plus_kw']["connectors"] == 1
    assert by_cpmeter['150_plus_kw']["sessions"] == 1
    assert by_cpmeter['150_plus_kw']["readings"] == 1
    assert by_cpmeter['150_plus_kw']["average_power_kw_milli"] == 60000
    assert by_cpmeter['22_to_49kw']["connectors"] == 1
    assert by_cpmeter['22_to_49kw']["readings"] == 1
    assert by_cpmeter['22_to_49kw']["max_power_kw_milli"] == 20000
    assert by_cpmeter['under_22kw']["connectors"] == 0
    assert report["sessions"] == 2
    assert report["readings"] == 2


def test_site_country_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-CTRY", "high", datetime(2026, 12, 10,
            9, tzinfo=UTC))
    ctryflt_site = make(conn, "site", country_code="DE", timezone="Europe/Berlin")
    ctryflt_point = make(conn, "charge_point", site_id=rid(ctryflt_site), vendor="Siemens")
    seeded_fault(conn, rid(ctryflt_point), "E-DE", "low", datetime(2026, 12, 11, 9, tzinfo=UTC))
    make(conn, "site", country_code="FR", timezone="Europe/Paris")
    report = cross_energy.site_country_faults(conn, *DEC)
    by_ctryflt = {row["country_code"]: row for row in report["countries"]}
    assert by_ctryflt['unknown']["sites"] == 1
    assert by_ctryflt['unknown']["faults"] == 1
    assert by_ctryflt['unknown']["severe"] == 1
    assert by_ctryflt['unknown']["open_faults"] == 1
    assert by_ctryflt['DE']["sites"] == 1
    assert by_ctryflt['DE']["faults"] == 1
    assert by_ctryflt['DE']["severe"] == 0
    assert by_ctryflt['FR']["sites"] == 1
    assert by_ctryflt['FR']["faults"] == 0
    assert report["faults"] == 2


def test_charge_point_age_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-AGE", "high", datetime(2026, 12, 10, 7,
            tzinfo=UTC))
    ageflt_old = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB",
            installed_on="2020-01-15")
    seeded_fault(conn, rid(ageflt_old), "E-OLD", "low", datetime(2026, 12, 11, 7, tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens",
            installed_on="2026-06-01")
    report = cross_energy.charge_point_age_band_faults(conn, date(2026, 12, 20))
    by_ageflt = {row["age_band"]: row for row in report["bands"]}
    assert by_ageflt['unknown']["charge_points"] == 1
    assert by_ageflt['unknown']["faults"] == 1
    assert by_ageflt['unknown']["severe"] == 1
    assert by_ageflt['over_3y']["charge_points"] == 1
    assert by_ageflt['over_3y']["faults"] == 1
    assert by_ageflt['over_3y']["severe"] == 0
    assert by_ageflt['under_1y']["charge_points"] == 1
    assert by_ageflt['under_1y']["faults"] == 0
    assert by_ageflt['1_to_3y']["charge_points"] == 0
    assert report["faults"] == 2


def test_vehicle_battery_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    battmeter_plain = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(battmeter_plain),
            recorded_at="2026-12-10T10:30:00Z", meter_mwh=11_000_000, power_kw_milli=50_000)
    battmeter_car = make(conn, "vehicle", customer_id=rid(network["customer"]),
            battery_capacity_kwh=82, connector_standard="ccs")
    battmeter_session = start_session(conn, network, vehicle_id=rid(battmeter_car),
            started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(battmeter_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    make(conn, "meter_reading", session_id=rid(battmeter_session),
            recorded_at="2026-12-14T10:20:00Z", meter_mwh=8_000_000, power_kw_milli=70_000)
    make(conn, "meter_reading", session_id=rid(battmeter_session),
            recorded_at="2026-12-14T10:50:00Z", meter_mwh=18_000_000, power_kw_milli=65_000)
    report = cross_energy.vehicle_battery_band_meter_readings(conn, *DEC)
    by_battmeter = {row["battery_band"]: row for row in report["bands"]}
    assert by_battmeter['no_vehicle']["sessions"] == 1
    assert by_battmeter['no_vehicle']["readings"] == 1
    assert by_battmeter['70_plus_kwh']["sessions"] == 1
    assert by_battmeter['70_plus_kwh']["readings"] == 2
    assert by_battmeter['70_plus_kwh']["readings_per_session_milli"] == 2000
    assert by_battmeter['70_plus_kwh']["max_power_kw_milli"] == 70000
    assert by_battmeter['under_40kwh']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["readings"] == 3
