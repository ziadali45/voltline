"""Cross-people reports: customer and vehicle attributes against activity. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_people
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_vehicle_model_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=12)
    modss_car = make(conn, "vehicle",
                     customer_id=rid(network["customer"]),
                     make="Tesla", model="Model 3",
                     connector_standard="ccs")
    modss_session = start_session(
        conn, network, vehicle_id=rid(modss_car),
        started_at=datetime(2026, 12, 15, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(modss_session),
                          actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 15, 11,
                                            tzinfo=UTC))
    report = cross_people.vehicle_model_sessions(conn, *DEC)
    by_modss = {row["model"]: row for row in report["models"]}
    assert by_modss['no_vehicle']["sessions"] == 1
    assert by_modss['no_vehicle']["vehicles"] == 0
    assert by_modss['Model 3']["sessions"] == 1
    assert by_modss['Model 3']["energy_mwh"] == 10000000
    assert by_modss['Model 3']["amount_cents"] == 500
    assert by_modss['Model 3']["vehicles"] == 1
    assert report["sessions"] == 2
    assert report["amount_cents"] == 1450
