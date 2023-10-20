"""Campaign analysis reports against seeded rollouts."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import make, make_campaign
from voltline.domain import campaign_analysis
from voltline.store import Record, rid


def test_campaign_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    draft_campaign = make_campaign(conn, name="Mix draft")
    rolling_campaign = make(conn, "firmware_campaign", name="Mix rolling",
                            target_version="2.1.0", status="rolling",
                            scheduled_for="2026-12-20")
    mix_point = make(conn, "charge_point", site_id=rid(network["site"]), serial="MIX-CP-2")
    make(conn, "campaign_target", campaign_id=rid(rolling_campaign),
         charge_point_id=rid(network["charge_point"]), status="updated")
    make(conn, "campaign_target", status="failed", campaign_id=rid(rolling_campaign),
         charge_point_id=rid(mix_point))
    make(conn, "campaign_target", campaign_id=rid(draft_campaign),
         charge_point_id=rid(network["charge_point"]), status="pending")
    mix_report = campaign_analysis.status_mix(conn, date(2026, 12, 31))
    mix_by_status = {row["campaign_status"]: row for row in mix_report["statuses"]}
    assert mix_by_status["rolling"]["campaigns"] == 1
    assert mix_by_status["rolling"]["targets"] == 2
    assert mix_by_status["rolling"]["completion_permille"] == 1000
    assert mix_by_status["rolling"]["failure_permille"] == 500
    assert mix_by_status["rolling"]["overdue_campaigns"] == 1
    assert mix_by_status["draft"]["open_targets"] == 1
    assert mix_by_status["completed"]["campaigns"] == 0
    assert mix_report["campaigns"] == 2 and mix_report["targets"] == 3
    assert mix_report["target_status_totals"]["failed"] == 1
