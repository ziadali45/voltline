"""Firmware campaigns and notifications."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import ACTOR, make, make_campaign
from voltline.domain import campaigns
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid


def test_campaign_full_cycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rollout_campaign = make_campaign(conn)
    rollout_cp_id = rid(network["charge_point"])
    rollout_target = campaigns.enrol_charge_point(
        conn, rid(rollout_campaign), rollout_cp_id, actor=ACTOR
    )
    assert rollout_target["previous_version"] == "1.0.0"
    rolled = campaigns.roll_out_campaign(conn, rid(rollout_campaign), actor=ACTOR)
    assert rolled["status"] == "rolling"
    assert rolled["targets_updating"] == 1
    reported = campaigns.report_target(conn, rid(rollout_target), "updated", actor=ACTOR)
    assert reported["status"] == "updated"
    assert reported["reported_at"] is not None
    updated_point = get_record(conn, get_entity("charge_point"), rollout_cp_id)
    assert updated_point["firmware_version"] == "2.0.0"
    finished = get_record(conn, get_entity("firmware_campaign"), rid(rollout_campaign))
    assert finished["status"] == "completed"


def test_rollback_restores_previous_version(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    rollback_campaign = make_campaign(conn)
    rollback_cp_id = rid(network["charge_point"])
    rollback_target = campaigns.enrol_charge_point(
        conn, rid(rollback_campaign), rollback_cp_id, actor=ACTOR
    )
    campaigns.roll_out_campaign(conn, rid(rollback_campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(rollback_target), "updated", actor=ACTOR)
    rolled_back = campaigns.roll_back_campaign(conn, rid(rollback_campaign), actor=ACTOR)
    assert rolled_back["status"] == "rolled_back"
    assert rolled_back["targets_rolled_back"] == 1
    restored_point = get_record(conn, get_entity("charge_point"), rollback_cp_id)
    assert restored_point["firmware_version"] == "1.0.0"


def test_failed_target_completes_campaign(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    failing_campaign = make_campaign(conn)
    failing_target = campaigns.enrol_charge_point(
        conn, rid(failing_campaign), rid(network["charge_point"]), actor=ACTOR
    )
    campaigns.roll_out_campaign(conn, rid(failing_campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(failing_target), "failed", actor=ACTOR)
    finished = get_record(conn, get_entity("firmware_campaign"), rid(failing_campaign))
    assert finished["status"] == "completed"
    unchanged_point = get_record(conn, get_entity("charge_point"), rid(network["charge_point"]))
    assert unchanged_point["firmware_version"] == "1.0.0"


def test_campaign_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    guarded_campaign = make_campaign(conn)
    with pytest.raises(ConflictError):
        campaigns.roll_out_campaign(conn, rid(guarded_campaign), actor=ACTOR)
    current = make(conn, "charge_point", site_id=network["site"]["id"], firmware_version="2.0.0")
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(conn, rid(guarded_campaign), rid(current), actor=ACTOR)
    guarded_target = campaigns.enrol_charge_point(
        conn, rid(guarded_campaign), rid(network["charge_point"]), actor=ACTOR
    )
    with pytest.raises(ValidationError):
        campaigns.report_target(conn, rid(guarded_target), "exploded", actor=ACTOR)
    with pytest.raises(StateError):
        campaigns.roll_back_campaign(conn, rid(guarded_campaign), actor=ACTOR)


def test_duplicate_enrolment_refused(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    duplicate_campaign = make_campaign(conn)
    duplicate_cp_id = rid(network["charge_point"])
    campaigns.enrol_charge_point(conn, rid(duplicate_campaign), duplicate_cp_id, actor=ACTOR)
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(conn, rid(duplicate_campaign), duplicate_cp_id, actor=ACTOR)


def test_notifications(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    queued = campaigns.queue_notification(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        channel="email",
        template="session_complete",
        payload_summary="20 kWh",
    )
    assert queued["status"] == "queued"
    sent = campaigns.mark_notification(conn, rid(queued), "sent", actor=ACTOR)
    assert sent["status"] == "sent"
    assert sent["sent_at"] is not None
    with pytest.raises(StateError):
        campaigns.mark_notification(conn, rid(queued), "failed", actor=ACTOR)
    second = campaigns.queue_notification(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        channel="sms",
        template="fault_alert",
    )
    with pytest.raises(ValidationError):
        campaigns.mark_notification(conn, rid(second), "delivered", actor=ACTOR)
    failed = campaigns.mark_notification(conn, rid(second), "failed", actor=ACTOR)
    assert failed["status"] == "failed"
    assert failed["sent_at"] is None
