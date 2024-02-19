"""Cross-grid reports: estate attributes against demand. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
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
