"""Session mix reports: linkage, payer and value shape."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, issued_invoice, make, start_session
from voltline.domain import charging, session_mix
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_linkage_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=3, external_id="EXT-LINK-1",
                      partner=make(conn, "roaming_partner", name="Link Partner"))
    issued_invoice(conn, network, day=4)
    link_vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]),
                        plate="LINK-1")
    link_started = start_session(conn, network, vehicle_id=rid(link_vehicle),
                                 started_at=datetime(2026, 12, 5, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(link_started), actor=ACTOR, end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 5, 11, tzinfo=UTC))
    link_report = session_mix.linkage_mix(conn, *DEC)
    assert link_report["sessions"] == 3
    assert link_report["with_external_id"] == 1
    assert link_report["with_invoice"] == 1
    assert link_report["with_vehicle"] == 1
    assert link_report["with_customer"] == 2
    assert link_report["with_partner"] == 1
    assert link_report["vehicle_permille"] == 333
    assert link_report["with_reservation"] == 0
    assert "EXT-LINK-1" not in str(link_report)
