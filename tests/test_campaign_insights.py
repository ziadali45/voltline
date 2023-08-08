"""Campaign and audit insights over seeded rollouts and mutations."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, make, make_campaign
from voltline.domain import accounts, audit_insights, campaign_insights, campaigns
from voltline.errors import ValidationError
from voltline.store import Record, rid

WIDE = (date(2020, 1, 1), date(2030, 12, 31))


def _point(conn: sqlite3.Connection, site_id: object, serial: str,
           **overrides: object) -> Record:
    return make(conn, "charge_point", site_id=site_id, serial=serial, **overrides)


def test_rollout_progress(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    progress_campaign = make_campaign(conn)
    site_id = network["site"]["id"]
    second = _point(conn, site_id, "CP-ROLL-2", vendor="Acme", model="Fast")
    north = make(conn, "site", code="NORTH", name="North Depot")
    third = _point(conn, north["id"], "CP-ROLL-3", vendor="Beta", model="Slow",
                   firmware_version="0.9.0")
    first_target = campaigns.enrol_charge_point(
        conn, rid(progress_campaign), rid(network["charge_point"]), actor=ACTOR)
    second_target = campaigns.enrol_charge_point(
        conn, rid(progress_campaign), rid(second), actor=ACTOR)
    campaigns.enrol_charge_point(conn, rid(progress_campaign), rid(third), actor=ACTOR)
    campaigns.roll_out_campaign(conn, rid(progress_campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(first_target), "updated", actor=ACTOR)
    campaigns.report_target(conn, rid(second_target), "failed", actor=ACTOR)
    progress = campaign_insights.rollout_progress(conn, rid(progress_campaign))
    assert progress["targets"] == 3
    assert progress["status_counts"] == {
        "pending": 0, "updating": 1, "updated": 1, "failed": 1,
        "rolled_back": 0}
    assert progress["decided"] == 2
    assert progress["completion_permille"] == 667
    assert progress["success_permille"] == 500
    assert progress["remaining_targets"][0]["serial"] == "CP-ROLL-3"
    assert progress["remaining_targets"][0]["site_code"] == "NORTH"
    assert {row["version"]: row["targets"]
            for row in progress["previous_versions"]} == {
                "1.0.0": 2, "0.9.0": 1}
    by_site = {row["site_code"]: row for row in progress["by_site"]}
    assert by_site["NORTH"]["remaining"] == 1
    assert by_site[network["site"]["code"]]["updated"] == 1
    assert progress["first_reported_at"] is not None
