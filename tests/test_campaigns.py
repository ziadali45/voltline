"""Firmware campaigns and notifications."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest
from conftest import ACTOR, make

from voltline.domain import campaigns
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record


def _campaign(conn: sqlite3.Connection) -> Record:
    return campaigns.create_campaign(
        conn, actor=ACTOR, name="Winter rollout", target_version="2.0.0",
        scheduled_for=date(2026, 12, 28),
    )


def test_campaign_full_cycle(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = int(network["charge_point"]["id"])  # type: ignore[arg-type]
    target = campaigns.enrol_charge_point(
        conn, int(campaign["id"]), cp_id, actor=ACTOR)  # type: ignore[arg-type]
    assert target["previous_version"] == "1.0.0"
    rolled = campaigns.roll_out_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert rolled["status"] == "rolling"
    assert rolled["targets_updating"] == 1
    reported = campaigns.report_target(conn, int(target["id"]), "updated", actor=ACTOR)  # type: ignore[arg-type]
    assert reported["status"] == "updated"
    assert reported["reported_at"] is not None
    charge_point = get_record(conn, get_entity("charge_point"), cp_id)
    assert charge_point["firmware_version"] == "2.0.0"
    finished = get_record(conn, get_entity("firmware_campaign"), int(campaign["id"]))  # type: ignore[arg-type]
    assert finished["status"] == "completed"


def test_rollback_restores_previous_version(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = int(network["charge_point"]["id"])  # type: ignore[arg-type]
    target = campaigns.enrol_charge_point(conn, int(campaign["id"]), cp_id, actor=ACTOR)  # type: ignore[arg-type]
    campaigns.roll_out_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]
    campaigns.report_target(conn, int(target["id"]), "updated", actor=ACTOR)  # type: ignore[arg-type]
    rolled_back = campaigns.roll_back_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert rolled_back["status"] == "rolled_back"
    assert rolled_back["targets_rolled_back"] == 1
    charge_point = get_record(conn, get_entity("charge_point"), cp_id)
    assert charge_point["firmware_version"] == "1.0.0"


def test_failed_target_completes_campaign(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    target = campaigns.enrol_charge_point(
        conn, int(campaign["id"]), int(network["charge_point"]["id"]), actor=ACTOR)  # type: ignore[arg-type]
    campaigns.roll_out_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]
    campaigns.report_target(conn, int(target["id"]), "failed", actor=ACTOR)  # type: ignore[arg-type]
    finished = get_record(conn, get_entity("firmware_campaign"), int(campaign["id"]))  # type: ignore[arg-type]
    assert finished["status"] == "completed"
    charge_point = get_record(
        conn, get_entity("charge_point"), int(network["charge_point"]["id"]))  # type: ignore[arg-type]
    assert charge_point["firmware_version"] == "1.0.0"


def test_campaign_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaign = _campaign(conn)
    with pytest.raises(ConflictError):
        campaigns.roll_out_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]
    current = make(conn, "charge_point", site_id=network["site"]["id"],
                   firmware_version="2.0.0")
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(
            conn, int(campaign["id"]), int(current["id"]), actor=ACTOR)  # type: ignore[arg-type]
    target = campaigns.enrol_charge_point(
        conn, int(campaign["id"]), int(network["charge_point"]["id"]), actor=ACTOR)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        campaigns.report_target(conn, int(target["id"]), "exploded", actor=ACTOR)  # type: ignore[arg-type]
    with pytest.raises(StateError):
        campaigns.roll_back_campaign(conn, int(campaign["id"]), actor=ACTOR)  # type: ignore[arg-type]


def test_duplicate_enrolment_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campaign = _campaign(conn)
    cp_id = int(network["charge_point"]["id"])  # type: ignore[arg-type]
    campaigns.enrol_charge_point(conn, int(campaign["id"]), cp_id, actor=ACTOR)  # type: ignore[arg-type]
    with pytest.raises(ConflictError):
        campaigns.enrol_charge_point(conn, int(campaign["id"]), cp_id, actor=ACTOR)  # type: ignore[arg-type]


def test_notifications(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    queued = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=int(network["customer"]["id"]),  # type: ignore[arg-type]
        channel="email", template="session_complete", payload_summary="20 kWh",
    )
    assert queued["status"] == "queued"
    sent = campaigns.mark_notification(conn, int(queued["id"]), "sent", actor=ACTOR)  # type: ignore[arg-type]
    assert sent["status"] == "sent"
    assert sent["sent_at"] is not None
    with pytest.raises(StateError):
        campaigns.mark_notification(conn, int(queued["id"]), "failed", actor=ACTOR)  # type: ignore[arg-type]
    second = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=int(network["customer"]["id"]),  # type: ignore[arg-type]
        channel="sms", template="fault_alert",
    )
    with pytest.raises(ValidationError):
        campaigns.mark_notification(conn, int(second["id"]), "delivered", actor=ACTOR)  # type: ignore[arg-type]
    failed = campaigns.mark_notification(conn, int(second["id"]), "failed", actor=ACTOR)  # type: ignore[arg-type]
    assert failed["status"] == "failed"
    assert failed["sent_at"] is None
