"""Firmware campaigns and customer notifications.

A campaign enrols charge points as targets; rolling it out marks
targets updating, and each target reports updated (which stamps the
charge point's firmware version) or failed. Rollback restores the
recorded previous version. Notifications are queued records with a
delivery outcome recorded by the operator's messaging system; Voltline
itself sends nothing, and says so.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, as_opt_str, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import format_ts, now_utc


def create_campaign(
    conn: sqlite3.Connection,
    *,
    actor: str,
    name: str,
    target_version: str,
    scheduled_for: date | None = None,
    notes: str | None = None,
) -> Record:
    return create_record(
        conn,
        get_entity("firmware_campaign"),
        {
            "name": name,
            "target_version": target_version,
            "status": "draft",
            "scheduled_for": scheduled_for.isoformat() if scheduled_for else None,
            "notes": notes,
        },
        actor=actor,
    )


def enrol_charge_point(
    conn: sqlite3.Connection, campaign_id: int, charge_point_id: int, *, actor: str
) -> Record:
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(campaign, "firmware_campaign", ("draft", "rolling"), "enrol into")
        charge_point = load(conn, "charge_point", charge_point_id)
        if charge_point.get("firmware_version") == campaign["target_version"]:
            raise ConflictError(
                f"charge point {charge_point_id} already runs"
                f" {campaign['target_version']}",
                code="already_current",
            )
        return create_record(
            conn,
            get_entity("campaign_target"),
            {
                "campaign_id": campaign_id,
                "charge_point_id": charge_point_id,
                "status": "pending",
                "previous_version": as_opt_str(charge_point, "firmware_version"),
            },
            actor=actor,
            allow_protected=True,
        )


def roll_out_campaign(conn: sqlite3.Connection, campaign_id: int, *, actor: str) -> Record:
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(campaign, "firmware_campaign", ("draft",), "roll out")
        targets = conn.execute(
            "SELECT id FROM campaign_targets WHERE campaign_id = ?"
            " AND status = 'pending' ORDER BY id",
            (campaign_id,),
        ).fetchall()
        if not targets:
            raise ConflictError(
                f"campaign {campaign_id} has no pending targets", code="no_targets"
            )
        for row in targets:
            update_record(
                conn, get_entity("campaign_target"), int(row["id"]),
                {"status": "updating"}, actor=actor,
            )
        updated = update_record(
            conn, get_entity("firmware_campaign"), campaign_id,
            {"status": "rolling"}, actor=actor,
        )
    return {**updated, "targets_updating": len(targets)}


def report_target(
    conn: sqlite3.Connection,
    target_id: int,
    outcome: str,
    *,
    actor: str,
    moment: datetime | None = None,
) -> Record:
    """Record a target outcome; success stamps the charge point firmware."""
    if outcome not in {"updated", "failed"}:
        raise ValidationError(f"unknown target outcome {outcome!r}", code="bad_outcome")
    with transaction(conn):
        target = load(conn, "campaign_target", target_id)
        require_status(target, "campaign_target", ("updating", "pending"), "report")
        campaign = load(conn, "firmware_campaign", as_int(target, "campaign_id"))
        updated = update_record(
            conn,
            get_entity("campaign_target"),
            target_id,
            {"status": outcome, "reported_at": format_ts(moment or now_utc())},
            actor=actor,
            allow_protected=True,
        )
        if outcome == "updated":
            update_record(
                conn,
                get_entity("charge_point"),
                as_int(target, "charge_point_id"),
                {"firmware_version": campaign["target_version"]},
                actor=actor,
            )
        remaining = conn.execute(
            "SELECT COUNT(*) AS n FROM campaign_targets WHERE campaign_id = ?"
            " AND status IN ('pending', 'updating')",
            (as_int(target, "campaign_id"),),
        ).fetchone()
        if int(remaining["n"]) == 0 and campaign["status"] == "rolling":
            update_record(
                conn, get_entity("firmware_campaign"), as_int(target, "campaign_id"),
                {"status": "completed"}, actor=actor,
            )
    return updated


def roll_back_campaign(conn: sqlite3.Connection, campaign_id: int, *, actor: str) -> Record:
    """Restore previous firmware versions on updated targets."""
    with transaction(conn):
        campaign = load(conn, "firmware_campaign", campaign_id)
        require_status(
            campaign, "firmware_campaign", ("rolling", "completed"), "roll back"
        )
        targets = conn.execute(
            "SELECT id, charge_point_id, previous_version FROM campaign_targets"
            " WHERE campaign_id = ? AND status = 'updated' ORDER BY id",
            (campaign_id,),
        ).fetchall()
        for row in targets:
            update_record(
                conn,
                get_entity("charge_point"),
                int(row["charge_point_id"]),
                {"firmware_version": row["previous_version"]},
                actor=actor,
            )
            update_record(
                conn, get_entity("campaign_target"), int(row["id"]),
                {"status": "rolled_back"}, actor=actor,
            )
        updated = update_record(
            conn, get_entity("firmware_campaign"), campaign_id,
            {"status": "rolled_back"}, actor=actor,
        )
    return {**updated, "targets_rolled_back": len(targets)}


def queue_notification(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    channel: str,
    template: str,
    payload_summary: str | None = None,
) -> Record:
    with transaction(conn):
        load(conn, "customer", customer_id)
        return create_record(
            conn,
            get_entity("notification"),
            {
                "customer_id": customer_id,
                "channel": channel,
                "template": template,
                "status": "queued",
                "payload_summary": payload_summary,
            },
            actor=actor,
        )


def mark_notification(
    conn: sqlite3.Connection,
    notification_id: int,
    outcome: str,
    *,
    actor: str,
    moment: datetime | None = None,
) -> Record:
    if outcome not in {"sent", "failed"}:
        raise ValidationError(f"unknown notification outcome {outcome!r}", code="bad_outcome")
    with transaction(conn):
        notification = load(conn, "notification", notification_id)
        require_status(notification, "notification", ("queued",), "mark")
        values: dict[str, object] = {"status": outcome}
        if outcome == "sent":
            values["sent_at"] = format_ts(moment or now_utc())
        return update_record(
            conn, get_entity("notification"), notification_id, values,
            actor=actor, allow_protected=True,
        )
