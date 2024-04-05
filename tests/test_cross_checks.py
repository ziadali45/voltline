"""Cross-check reports: exposure joined across queues. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import make, make_campaign
from voltline.domain import cross_checks
from voltline.store import Record, rid


def test_campaign_target_charge_point_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtcp_campaign = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(network["charge_point"]), status="updated")
    tgtcp_offline = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22, status="offline")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(tgtcp_offline), status="failed")
    tgtcp_faulted = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB",
            max_power_kw=150, status="faulted")
    make(conn, "campaign_target", campaign_id=rid(tgtcp_campaign),
            charge_point_id=rid(tgtcp_faulted), status="pending")
    report = cross_checks.campaign_target_charge_point_status(conn)
    by_tgtcp = {row["charge_point_status"]: row for row in report["statuses"]}
    assert by_tgtcp['online']["charge_points"] == 1
    assert by_tgtcp['online']["targets"] == 1
    assert by_tgtcp['online']["updated"] == 1
    assert by_tgtcp['offline']["targets"] == 1
    assert by_tgtcp['offline']["failed"] == 1
    assert by_tgtcp['faulted']["targets"] == 1
    assert by_tgtcp['faulted']["pending"] == 1
    assert by_tgtcp['maintenance']["charge_points"] == 0
    assert report["targets"] == 3
