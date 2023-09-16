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


def test_failure_clusters(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cluster_campaign = make_campaign(conn, name="Cluster check")
    cluster_home_site = network["site"]["id"]
    north = make(conn, "site", code="NORTH2", name="North Two")
    seeds = [
        _point(conn, cluster_home_site, "CP-FAIL-1", vendor="Acme", model="Fast"),
        _point(conn, cluster_home_site, "CP-FAIL-2", vendor="Acme", model="Fast"),
        _point(conn, north["id"], "CP-FAIL-3", vendor="Beta", model="Slow",
               firmware_version="0.9.0"),
        _point(conn, cluster_home_site, "CP-OK-1", vendor="Acme", model="Fast"),
    ]
    targets = [campaigns.enrol_charge_point(conn, rid(cluster_campaign), rid(point),
                                            actor=ACTOR) for point in seeds]
    campaigns.roll_out_campaign(conn, rid(cluster_campaign), actor=ACTOR)
    for target in targets[:3]:
        campaigns.report_target(conn, rid(target), "failed", actor=ACTOR)
    campaigns.report_target(conn, rid(targets[3]), "updated", actor=ACTOR)
    clusters = campaign_insights.failure_clusters(conn, rid(cluster_campaign))
    assert clusters["targets"] == 4
    assert clusters["failed"] == 3
    assert clusters["updated"] == 1
    assert clusters["failure_permille"] == 750
    assert clusters["by_vendor"] == [
        {"value": "Acme", "failed": 2}, {"value": "Beta", "failed": 1}]
    assert clusters["by_model"][0] == {"value": "Fast", "failed": 2}
    assert clusters["by_previous_version"][0] == {
        "value": "1.0.0", "failed": 2}
    assert clusters["by_site"][0]["failed"] == 2
    assert [row["serial"] for row in clusters["failed_targets"]] == [
        "CP-FAIL-1", "CP-FAIL-2", "CP-FAIL-3"]


def test_campaign_readiness(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaign = make_campaign(conn, name="Readiness check")
    readiness_home_site = network["site"]["id"]
    _point(conn, readiness_home_site, "CP-CURRENT", firmware_version="2.0.0")
    _point(conn, readiness_home_site, "CP-FAULTED", status="faulted")
    _point(conn, readiness_home_site, "CP-WORKSHOP", status="maintenance")
    _point(conn, readiness_home_site, "CP-RETIRED", status="decommissioned")
    _point(conn, readiness_home_site, "CP-UNKNOWN", firmware_version=None)
    enrolled = _point(conn, readiness_home_site, "CP-ENROLLED", firmware_version="1.5.0")
    campaigns.enrol_charge_point(conn, rid(campaign), rid(enrolled), actor=ACTOR)
    readiness = campaign_insights.campaign_readiness(
        conn, rid(campaign), limit=1)
    assert readiness["fleet"] == 7
    assert readiness["counts"] == {
        "eligible": 1, "unknown_firmware": 1, "enrolled": 1,
        "already_current": 1, "blocked_faulted": 1,
        "blocked_maintenance": 1, "decommissioned": 1}
    assert readiness["candidates_total"] == 2
    assert readiness["truncated"] is True
    assert readiness["candidates"][0]["classification"] == "eligible"
    assert readiness["candidates_by_site"][0]["candidates"] == 2
    full = campaign_insights.campaign_readiness(conn, rid(campaign), limit=10)
    assert {row["classification"] for row in full["candidates"]} == {
        "eligible", "unknown_firmware"}
    with pytest.raises(ValidationError):
        campaign_insights.campaign_readiness(conn, rid(campaign), limit=0)


def test_actor_activity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaigns.create_campaign(
        conn, actor="night-operator", name="Night rollout", target_version="2.0.0")
    accounts.issue_api_key(conn, actor="security-operator", label="audit-key",
                           customer_id=rid(network["customer"]))
    campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        channel="email", template="audit_notice")
    activity = audit_insights.actor_activity(conn, *WIDE, limit=2)
    by_actor = {row["actor"]: row for row in
                audit_insights.actor_activity(conn, *WIDE, limit=50)["actors"]}
    assert by_actor["night-operator"]["mutations"] == 1
    assert by_actor["night-operator"]["by_action"] == {"create": 1}
    assert by_actor["security-operator"]["mutations"] == 1
    assert by_actor[ACTOR]["mutations"] >= 6
    assert by_actor[ACTOR]["entities"] >= 3
    assert activity["distinct_actors"] == 3
    assert activity["truncated"] is True
    assert activity["total_mutations"] == sum(
        row["mutations"] for row in by_actor.values())
    with pytest.raises(ValidationError):
        audit_insights.actor_activity(conn, *WIDE, limit=101)


def test_entity_activity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaigns.create_campaign(conn, actor="night-operator",
                              name="Entity rollout", target_version="2.0.0")
    accounts.issue_api_key(
        conn, actor="security-operator", label="entity-key",
        customer_id=rid(network["customer"]))
    campaigns.queue_notification(conn, actor=ACTOR,
                                 customer_id=rid(network["customer"]),
                                 channel="sms", template="entity_notice")
    activity = audit_insights.entity_activity(conn, *WIDE)
    by_entity = {row["entity"]: row for row in activity["entities"]}
    assert by_entity["firmware_campaign"]["mutations"] == 1
    assert by_entity["api_key"]["mutations"] == 1
    assert by_entity["notification"]["mutations"] == 1
    assert by_entity["site"]["by_action"] == {"create": 1}
    assert activity["total_mutations"] == sum(
        entity_row["mutations"] for entity_row in activity["entities"])
    assert activity["hotspot"] == activity["entities"][0]["entity"]
    assert 0 < activity["hotspot_share_permille"] <= 1000
    assert sum(row["share_permille"] for row in activity["entities"]) >= 990
    empty = audit_insights.entity_activity(
        conn, date(2001, 1, 1), date(2001, 1, 31))
    assert empty["total_mutations"] == 0
    assert empty["hotspot"] is None


def test_trail_check(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaigns.queue_notification(conn, actor=ACTOR, channel="push",
                                 customer_id=rid(network["customer"]),
                                 template="trail_notice")
    sound = audit_insights.trail_check(conn, *WIDE)
    assert sound["sound"] is True
    assert sound["anomalies"] == []
    assert sound["total_rows"] >= 6
    assert sound["checks"]["missing_entity_id"] == 0
    assert sound["checks"]["unknown_action"] == 0
    # A row written around the store: no entity id, unknown action.
    conn.execute(
        "INSERT INTO audit_log (recorded_at, actor, action, entity,"
        " entity_id, before_json, after_json)"
        " VALUES ('2026-12-25T00:00:00Z', 'rogue', 'explode', 'site',"
        " NULL, NULL, NULL)")
    checked = audit_insights.trail_check(conn, *WIDE)
    assert checked["sound"] is False
    assert checked["checks"]["missing_entity_id"] == 1
    assert checked["checks"]["unknown_action"] == 1
    assert {row["check"] for row in checked["anomalies"]} == {
        "missing_entity_id", "unknown_action"}
    assert checked["total_rows"] == sound["total_rows"] + 1
