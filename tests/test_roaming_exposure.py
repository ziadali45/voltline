"""Roaming exposure reports: concentration, status and due shape."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import roaming_exposure
from voltline.store import Record


def test_roaming_partner_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    trading_partner = make(conn, "roaming_partner", name="Trading Partner",
                           commission_bps=1000, status="active")
    completed_session(conn, network, day=12, partner=trading_partner,
                      external_id="PS-1")
    make(conn, "roaming_partner", name="Paused Partner", status="suspended")
    make(conn, "roaming_partner", name="Gone Partner", status="terminated")
    pstatus_report = roaming_exposure.partner_status_mix(conn, *DEC)
    pstatus_by_label = {row["status"]: row for row in pstatus_report["statuses"]}
    assert pstatus_by_label["active"]["partners"] == 1
    assert pstatus_by_label["active"]["gross_cents"] == 950
    assert pstatus_by_label["active"]["commission_cents"] == 95
    assert pstatus_by_label["active"]["net_cents"] == 855
    assert pstatus_by_label["suspended"]["sessions"] == 0
    assert pstatus_by_label["terminated"]["share_permille"] == 333
    assert pstatus_report["partners"] == 3
    assert pstatus_report["net_cents"] == 855
