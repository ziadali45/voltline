"""Firmware campaigns and notifications."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, make
from voltline.domain import campaigns
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid


def _campaign(conn: sqlite3.Connection) -> Record:
    return campaigns.create_campaign(
        conn, actor=ACTOR, name="Winter rollout", target_version="2.0.0",
        scheduled_for=date(2026, 12, 28),
    )


def test_campaign_full_cycle(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = rid(network["charge_point"])
    target = campaigns.enrol_charge_point(
        conn, rid(campaign), cp_id, actor=ACTOR)
    assert target["previous_version"] == "1.0.0"
    rolled = campaigns.roll_out_campaign(conn, rid(campaign), actor=ACTOR)
    assert rolled["status"] == "rolling"
    assert rolled["targets_updating"] == 1
    reported = campaigns.report_target(conn, rid(target), "updated", actor=ACTOR)
    assert reported["status"] == "updated"
    assert reported["reported_at"] is not None
    charge_point = get_record(conn, get_entity("charge_point"), cp_id)
    assert charge_point["firmware_version"] == "2.0.0"
    finished = get_record(conn, get_entity("firmware_campaign"), rid(campaign))
    assert finished["status"] == "completed"


def test_rollback_restores_previous_version(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = rid(network["charge_point"])
    target = campaigns.enrol_charge_point(conn, rid(campaign), cp_id, actor=ACTOR)
    campaigns.roll_out_campaign(conn, rid(campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(target), "updated", actor=ACTOR)
    rolled_back = campaigns.roll_back_campaign(conn, rid(campaign), actor=ACTOR)
    assert rolled_back["status"] == "rolled_back"
    assert rolled_back["targets_rolled_back"] == 1
    charge_point = get_record(conn, get_entity("charge_point"), cp_id)
    assert charge_point["firmware_version"] == "1.0.0"


def test_failed_target_completes_campaign(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    target = campaigns.enrol_charge_point(
        conn, rid(campaign), rid(network["charge_point"]), actor=ACTOR)
    campaigns.roll_out_campaign(conn, rid(campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(target), "failed", actor=ACTOR)
    finished = get_record(conn, get_entity("firmware_campaign"), rid(campaign))
    assert finished["status"] == "completed"
    charge_point = get_record(
        conn, get_entity("charge_point"), rid(network["charge_point"]))
    assert charge_point["firmware_version"] == "1.0.0"


def test_campaign_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaign = _campaign(conn)
    with pytest.raises(ConflictError):
        campaigns.roll_out_campaign(conn, rid(campaign), actor=ACTOR)
    current = make(conn, "charge_point", site_id=network["site"]["id"],
                   firmware_version="2.0.0")
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(
            conn, rid(campaign), rid(current), actor=ACTOR)
    target = campaigns.enrol_charge_point(
        conn, rid(campaign), rid(network["charge_point"]), actor=ACTOR)
    with pytest.raises(ValidationError):
        campaigns.report_target(conn, rid(target), "exploded", actor=ACTOR)
    with pytest.raises(StateError):
        campaigns.roll_back_campaign(conn, rid(campaign), actor=ACTOR)


def test_duplicate_enrolment_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = rid(network["charge_point"])
    campaigns.enrol_charge_point(conn, rid(campaign), cp_id, actor=ACTOR)
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(conn, rid(campaign), cp_id, actor=ACTOR)


def test_notifications(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    queued = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        channel="email", template="session_complete", payload_summary="20 kWh",
    )
    assert queued["status"] == "queued"
    sent = campaigns.mark_notification(conn, rid(queued), "sent", actor=ACTOR)
    assert sent["status"] == "sent"
    assert sent["sent_at"] is not None
    with pytest.raises(StateError):
        campaigns.mark_notification(conn, rid(queued), "failed", actor=ACTOR)
    second = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(network["customer"]),
        channel="sms", template="fault_alert",
    )
    with pytest.raises(ValidationError):
        campaigns.mark_notification(conn, rid(second), "delivered", actor=ACTOR)
    failed = campaigns.mark_notification(conn, rid(second), "failed", actor=ACTOR)
    assert failed["status"] == "failed"
    assert failed["sent_at"] is None
