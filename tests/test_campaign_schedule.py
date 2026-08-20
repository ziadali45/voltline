"""Campaign schedule reports: vendor outcomes, horizon and age."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, make
from voltline.domain import campaign_schedule
from voltline.store import Record, rid


def test_campaign_age_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    stale_campaign = make(
        conn,
        "firmware_campaign",
        name="Stale Rollout",
        status="rolling",
        scheduled_for="2026-11-15",
    )
    seeded_point_id = rid(network["charge_point"])
    stale_target = make(
        conn,
        "campaign_target",
        status="updated",
        charge_point_id=seeded_point_id,
        campaign_id=rid(stale_campaign),
    )
    assert stale_target["status"] == "updated"
    age_point = make(conn, "charge_point", serial="AGE-CP-2", site_id=rid(network["site"]))
    failed_target = make(
        conn,
        "campaign_target",
        charge_point_id=rid(age_point),
        status="failed",
        campaign_id=rid(stale_campaign),
    )
    assert failed_target["status"] == "failed"
    make(
        conn,
        "firmware_campaign",
        name="Recent Rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    make(
        conn,
        "firmware_campaign",
        name="January Rollout",
        target_version="2.2.0",
        scheduled_for="2027-01-05",
        status="draft",
    )
    make(
        conn,
        "firmware_campaign",
        name="Spring Rollout",
        target_version="3.0.0",
        status="draft",
        scheduled_for="2027-03-01",
    )
    age_report = campaign_schedule.age_profile(conn, date(2026, 12, 31))
    age_by_band = {row["age_band"]: row for row in age_report["bands"]}
    assert age_by_band["overdue_30plus"]["campaigns"] == 1
    assert age_by_band["overdue_30plus"]["targets"] == 2
    assert age_by_band["overdue_30plus"]["success_permille"] == 500
    assert age_by_band["overdue"]["rolling"] == 1
    assert age_by_band["due_7_days"]["campaigns"] == 1
    assert age_by_band["due_30_days"]["campaigns"] == 0
    assert age_by_band["later"]["campaigns"] == 1
    assert age_report["overdue_campaigns"] == 2
    assert age_report["campaigns"] == 4


def test_campaign_weekday_schedule(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cday_point = rid(network["charge_point"])
    monday_rollout = make(
        conn,
        "firmware_campaign",
        name="Monday Rollout",
        status="rolling",
        target_version="2.0.0",
        scheduled_for="2026-12-07",
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(monday_rollout),
        charge_point_id=cday_point,
        status="updated",
    )
    make(
        conn,
        "firmware_campaign",
        name="Monday Draft",
        status="draft",
        target_version="2.1.0",
        scheduled_for="2026-12-14",
    )
    saturday_rollout = make(
        conn,
        "firmware_campaign",
        name="Saturday Rollout",
        status="completed",
        scheduled_for="2026-12-12",
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(saturday_rollout),
        charge_point_id=cday_point,
        status="failed",
    )
    cday_report = campaign_schedule.scheduled_weekday(conn, *DEC)
    cday_by_label = {row["weekday"]: row for row in cday_report["weekdays"]}
    assert cday_by_label["monday"]["campaigns"] == 2
    assert cday_by_label["monday"]["targets"] == 1
    assert cday_by_label["monday"]["updated_targets"] == 1
    assert cday_by_label["monday"]["versions"] == 2
    assert cday_by_label["saturday"]["failed_targets"] == 1
    assert cday_by_label["saturday"]["failure_permille"] == 1000
    assert cday_by_label["sunday"]["campaigns"] == 0
    assert cday_report["busiest_weekday"] == "monday"
    assert cday_report["weekend_campaigns"] == 1
    assert cday_report["campaigns"] == 3
