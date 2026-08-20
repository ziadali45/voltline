"""Campaign analysis reports against seeded rollouts."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import make, make_campaign
from voltline.domain import campaign_analysis, campaign_schedule
from voltline.store import Record, rid


def test_campaign_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    draft_campaign = make_campaign(conn, name="Mix draft")
    rolling_campaign = make(
        conn,
        "firmware_campaign",
        name="Mix rolling",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    mix_point = make(conn, "charge_point", site_id=rid(network["site"]), serial="MIX-CP-2")
    make(
        conn,
        "campaign_target",
        campaign_id=rid(rolling_campaign),
        charge_point_id=rid(network["charge_point"]),
        status="updated",
    )
    make(
        conn,
        "campaign_target",
        status="failed",
        campaign_id=rid(rolling_campaign),
        charge_point_id=rid(mix_point),
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(draft_campaign),
        charge_point_id=rid(network["charge_point"]),
        status="pending",
    )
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


def test_campaign_version_adoption(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    adoption_campaign = make(
        conn,
        "firmware_campaign",
        name="Adoption wave",
        target_version="2.0.0",
        status="rolling",
        scheduled_for="2026-12-15",
    )
    adoption_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="ADOPT-CP-2",
        firmware_version="2.0.0",
    )
    seeded_adoption_point = rid(network["charge_point"])
    make(
        conn,
        "campaign_target",
        campaign_id=rid(adoption_campaign),
        status="updated",
        charge_point_id=seeded_adoption_point,
    )
    make(
        conn,
        "campaign_target",
        status="failed",
        campaign_id=rid(adoption_campaign),
        charge_point_id=rid(adoption_point),
    )
    adoption_report = campaign_analysis.version_adoption(conn)
    adoption_lead = adoption_report["versions"][0]
    assert adoption_lead["target_version"] == "2.0.0"
    assert adoption_lead["campaigns"] == 1 and adoption_lead["targets"] == 2
    assert adoption_lead["success_permille"] == 500
    assert adoption_lead["charge_points_on_version"] == 1
    assert adoption_lead["fleet_adoption_permille"] == 500
    assert adoption_report["fleet_charge_points"] == 2
    assert adoption_report["open_targets"] == 0


def test_campaign_site_exposure(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    exposure_campaign = make_campaign(conn, name="Exposure wave")
    quiet_site = make(conn, "site", name="Quiet depot", code="QUIET-1")
    make(conn, "charge_point", site_id=rid(quiet_site), serial="QUIET-CP-1")
    exposure_point = make(conn, "charge_point", site_id=rid(network["site"]), serial="EXPOSE-CP-2")
    seeded_exposure_point = rid(network["charge_point"])
    make(
        conn,
        "campaign_target",
        campaign_id=rid(exposure_campaign),
        status="pending",
        charge_point_id=seeded_exposure_point,
    )
    make(
        conn,
        "campaign_target",
        status="failed",
        campaign_id=rid(exposure_campaign),
        charge_point_id=rid(exposure_point),
    )
    exposure_report = campaign_analysis.site_exposure(conn)
    exposure_by_code = {row["site_code"]: row for row in exposure_report["sites"]}
    seeded_exposure = exposure_by_code[network["site"]["code"]]
    assert seeded_exposure["targets"] == 2 and seeded_exposure["open_targets"] == 1
    assert seeded_exposure["failure_permille"] == 1000
    assert seeded_exposure["remaining_permille"] == 500
    assert seeded_exposure["targets_per_charge_point_milli"] == 1000
    assert exposure_by_code["QUIET-1"]["targets"] == 0
    assert exposure_report["untouched_sites"] == 1


def test_campaign_vendor_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vendor_campaign = make_campaign(conn, name="Vendor wave")
    acme_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="ACME-CP-1",
        vendor="Acme",
        model="VoltBox",
    )
    acme_second = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="ACME-CP-2",
        vendor="Acme",
        model="VoltBox",
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(vendor_campaign),
        charge_point_id=rid(acme_point),
        status="updated",
    )
    make(
        conn,
        "campaign_target",
        status="failed",
        campaign_id=rid(vendor_campaign),
        charge_point_id=rid(acme_second),
    )
    vendor_report = campaign_schedule.vendor_outcomes(conn)
    vendor_by_name = {row["vendor"]: row for row in vendor_report["vendor_models"]}
    assert vendor_by_name["Acme"]["charge_points"] == 2
    assert vendor_by_name["Acme"]["targets"] == 2
    assert vendor_by_name["Acme"]["success_permille"] == 500
    assert vendor_by_name["unknown"]["targets"] == 0
    assert vendor_report["failed_targets"] == 1
    assert vendor_report["unknown_groups"] == 1


def test_campaign_schedule_horizon(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    overdue_campaign = make(
        conn,
        "firmware_campaign",
        name="Horizon overdue",
        target_version="3.0.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    make(
        conn,
        "firmware_campaign",
        name="Horizon soon",
        target_version="3.1.0",
        status="draft",
        scheduled_for="2027-01-05",
    )
    make(
        conn,
        "firmware_campaign",
        name="Horizon unscheduled",
        target_version="3.2.0",
        status="draft",
    )
    make(
        conn,
        "firmware_campaign",
        name="Horizon done",
        target_version="2.9.0",
        status="completed",
        scheduled_for="2026-12-01",
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(overdue_campaign),
        charge_point_id=rid(network["charge_point"]),
        status="updating",
    )
    horizon_report = campaign_schedule.schedule_horizon(conn, date(2026, 12, 31))
    horizon_by_label = {row["horizon"]: row for row in horizon_report["horizons"]}
    assert horizon_by_label["overdue"]["campaigns"] == 1
    assert horizon_by_label["overdue"]["open_targets"] == 1
    assert horizon_by_label["next_7_days"]["campaigns"] == 1
    assert horizon_by_label["unscheduled"]["campaigns"] == 1
    assert horizon_report["open_campaigns"] == 3
    assert horizon_report["scheduled_permille"] == 667


def test_campaign_target_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tgt_campaign = make_campaign(conn, name="Target mix rollout")
    tgt_second = make(
        conn,
        "firmware_campaign",
        status="rolling",
        name="Target mix second",
        scheduled_for="2026-12-21",
        target_version="2.1.0",
    )
    tgt_point = rid(network["charge_point"])
    tgt_other_point = make(
        conn, "charge_point", site_id=rid(network["site"]), serial="TGT-CP-2", vendor="VoltWorks"
    )
    make(
        conn,
        "campaign_target",
        campaign_id=rid(tgt_campaign),
        charge_point_id=tgt_point,
        status="updated",
    )
    make(
        conn,
        "campaign_target",
        status="failed",
        campaign_id=rid(tgt_campaign),
        charge_point_id=rid(tgt_other_point),
    )
    make(
        conn,
        "campaign_target",
        charge_point_id=tgt_point,
        status="pending",
        campaign_id=rid(tgt_second),
    )
    make(
        conn,
        "campaign_target",
        charge_point_id=rid(tgt_other_point),
        status="updating",
        campaign_id=rid(tgt_second),
    )
    tgt_report = campaign_analysis.target_status_mix(conn)
    tgt_by_status = {row["status"]: row for row in tgt_report["statuses"]}
    assert tgt_by_status["updated"]["targets"] == 1
    assert tgt_by_status["updated"]["campaigns"] == 1
    assert tgt_by_status["failed"]["charge_points"] == 1
    assert tgt_by_status["pending"]["versions"] == 1
    assert tgt_by_status["updating"]["share_permille"] == 250
    assert tgt_by_status["rolled_back"]["targets"] == 0
    assert tgt_report["targets"] == 4
    assert tgt_report["decided_targets"] == 2
    assert tgt_report["success_permille"] == 500
    assert tgt_report["open_targets"] == 2
