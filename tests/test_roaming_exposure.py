"""Roaming exposure reports: concentration, status and due shape."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import ACTOR, DEC, completed_session, make
from voltline.domain import roaming, roaming_exposure
from voltline.store import Record, rid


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


def test_settlement_due_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    due_partner = make(conn, "roaming_partner", name="Due Partner",
                       commission_bps=1000)
    completed_session(conn, network, day=13, partner=due_partner, external_id="DUE-1")
    # December period ends Thursday 2026-12-31; +2 days lands Saturday.
    roaming.generate_settlement(conn, actor=ACTOR, partner_id=rid(due_partner),
                                period_start=DEC[0], period_end=DEC[1], due_days=2)
    second_partner = make(conn, "roaming_partner", name="Weekend Partner",
                          commission_bps=1200)
    completed_session(conn, network, day=14, partner=second_partner,
                      external_id="DUE-2")
    roaming.generate_settlement(conn, actor=ACTOR, due_days=3,
                                partner_id=rid(second_partner),
                                period_start=date(2026, 11, 1), period_end=DEC[1])
    due_report = roaming_exposure.settlement_due_weekday(conn, date(2027, 1, 1),
                                                         date(2027, 1, 31))
    due_by_label = {row["weekday"]: row for row in due_report["weekdays"]}
    assert due_by_label["saturday"]["settlements"] == 1
    assert due_by_label["saturday"]["open_net_cents"] == 855
    assert due_by_label["sunday"]["settlements"] == 1
    assert due_by_label["monday"]["settlements"] == 0
    assert due_report["settlements"] == 2
    assert due_report["weekend_settlements"] == 2
    assert due_report["open"] == 2
